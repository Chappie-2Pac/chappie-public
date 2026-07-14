#!/usr/bin/env python3
"""
Quality gate for JSONL training datasets.
"""

from __future__ import annotations

import argparse
import json
import hashlib
from pathlib import Path
from typing import Iterable, Optional


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Quality gate for JSONL datasets")
    parser.add_argument("--input", default="train_chunks_dedup.jsonl", help="Input JSONL")
    parser.add_argument("--output", default="quality_filtered.jsonl", help="Output JSONL")
    parser.add_argument("--report", default="quality_report.json", help="Report JSON")
    parser.add_argument("--min-chars", type=int, default=200, help="Min characters")
    parser.add_argument("--max-chars", type=int, default=4000, help="Max characters")
    parser.add_argument("--lang", help="Comma-separated language filter (langdetect)")
    parser.add_argument(
        "--keywords-from-dataset",
        action="store_true",
        help="Use dataset-provided keywords field for filtering",
    )
    parser.add_argument(
        "--keyword-field",
        default="keywords",
        help="Field name for dataset keywords (default: keywords)",
    )
    parser.add_argument(
        "--keyword-min-hits",
        type=int,
        default=1,
        help="Minimum keyword hits required when keyword filtering is active",
    )
    parser.add_argument(
        "--no-dedup",
        action="store_true",
        help="Disable duplicate filtering",
    )
    return parser.parse_args()


def load_jsonl(path: Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def extract_text(item: dict) -> Optional[str]:
    for key in ("text", "input", "content"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def normalize(text: str) -> str:
    return " ".join(text.lower().split())


def sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def normalize_keywords(raw: object) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        values = raw
    elif isinstance(raw, str):
        values = raw.split(",")
    else:
        values = [raw]
    keywords: list[str] = []
    for value in values:
        text = str(value).strip().lower()
        if text:
            keywords.append(text)
    return keywords


def count_keyword_hits(text: str, keywords: list[str]) -> int:
    if not text or not keywords:
        return 0
    lowered = text.lower()
    return sum(1 for keyword in keywords if keyword in lowered)


def main() -> None:
    args = parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)
    report_path = Path(args.report)

    if not input_path.exists():
        raise FileNotFoundError(input_path)

    languages = None
    if args.lang:
        languages = {lang.strip().lower() for lang in args.lang.split(",") if lang.strip()}

    detect_lang = None
    if languages:
        try:
            from langdetect import detect  # type: ignore

            detect_lang = detect
        except Exception:
            detect_lang = None

    seen_hashes = set()
    stats = {
        "total": 0,
        "kept": 0,
        "dropped_short": 0,
        "dropped_long": 0,
        "dropped_duplicate": 0,
        "dropped_language": 0,
        "dropped_keyword": 0,
        "language_counts": {},
        "langdetect_available": bool(detect_lang),
        "keywords_from_dataset": bool(args.keywords_from_dataset),
        "keyword_field": args.keyword_field if args.keywords_from_dataset else None,
        "keyword_min_hits": args.keyword_min_hits if args.keywords_from_dataset else None,
        "keyword_records": 0,
        "keyword_missing": 0,
    }

    with output_path.open("w", encoding="utf-8") as out:
        for item in load_jsonl(input_path):
            stats["total"] += 1
            text = extract_text(item)
            if not text:
                stats["dropped_short"] += 1
                continue

            length = len(text)
            if length < args.min_chars:
                stats["dropped_short"] += 1
                continue
            if args.max_chars > 0 and length > args.max_chars:
                stats["dropped_long"] += 1
                continue

            if not args.no_dedup:
                digest = sha1(normalize(text))
                if digest in seen_hashes:
                    stats["dropped_duplicate"] += 1
                    continue
                seen_hashes.add(digest)

            if args.keywords_from_dataset and args.keyword_min_hits > 0:
                keywords = normalize_keywords(item.get(args.keyword_field))
                if keywords:
                    stats["keyword_records"] += 1
                    hits = count_keyword_hits(text, keywords)
                    if hits < args.keyword_min_hits:
                        stats["dropped_keyword"] += 1
                        continue
                else:
                    stats["keyword_missing"] += 1

            if detect_lang:
                try:
                    lang = detect_lang(text)
                except Exception:
                    lang = "unknown"
                stats["language_counts"][lang] = stats["language_counts"].get(lang, 0) + 1
                if languages and lang not in languages:
                    stats["dropped_language"] += 1
                    continue

            out.write(json.dumps(item, ensure_ascii=False) + "\n")
            stats["kept"] += 1

    report_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Kept: {stats['kept']} / {stats['total']}")
    print(f"Report: {report_path.resolve()}")


if __name__ == "__main__":
    main()
