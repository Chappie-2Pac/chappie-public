#!/usr/bin/env python3
"""
Add or refresh keyword lists for JSONL training datasets.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Add keywords to JSONL datasets")
    parser.add_argument(
        "--input",
        action="append",
        help="Input JSONL file or folder (repeatable).",
    )
    parser.add_argument(
        "--output",
        help="Output file for a single input (default: <input>.keywords.jsonl).",
    )
    parser.add_argument(
        "--output-dir",
        help="Output directory for multiple inputs (default: alongside input).",
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Overwrite input files in place.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing keywords field.",
    )
    parser.add_argument(
        "--keyword-field",
        default="keywords",
        help="Keyword field name (default: keywords).",
    )
    parser.add_argument(
        "--max-keywords",
        type=int,
        default=18,
        help="Maximum keywords per entry (default: 18).",
    )
    parser.add_argument(
        "--min-chars",
        type=int,
        default=0,
        help="Minimum text length to compute keywords (default: 0).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report counts without writing output.",
    )
    return parser.parse_args()


def _tokenize(text: str) -> List[str]:
    return [token for token in re.findall(r"[a-z0-9]+", text.lower()) if token]


def _extract_keywords(text: str, max_keywords: int) -> List[str]:
    counts: Dict[str, int] = {}
    for token in _tokenize(text):
        counts[token] = counts.get(token, 0) + 1
    if not counts:
        return []
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [token for token, _ in ranked[: max(1, max_keywords)]]


def _load_jsonl(path: Path) -> Iterable[Tuple[Dict[str, object], str]]:
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            raw = line.strip()
            if not raw:
                continue
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                yield payload, raw


def _resolve_inputs(items: Optional[List[str]]) -> List[Path]:
    paths: List[Path] = []
    for item in items or []:
        path = Path(item).expanduser()
        if path.is_dir():
            paths.extend(sorted(path.glob("*.jsonl")))
        elif path.is_file():
            paths.append(path)
    return paths


def _extract_text(payload: Dict[str, object]) -> str:
    instruction = str(payload.get("instruction") or "").strip()
    input_text = str(payload.get("input") or "").strip()
    output_text = str(payload.get("output") or "").strip()
    parts = [part for part in (instruction, input_text, output_text) if part]
    if parts:
        return "\n".join(parts).strip()
    for key in ("text", "content", "body"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _derive_output_path(
    input_path: Path,
    *,
    output: Optional[str],
    output_dir: Optional[str],
    in_place: bool,
) -> Path:
    if in_place:
        return input_path
    if output:
        return Path(output).expanduser()
    if output_dir:
        return Path(output_dir).expanduser() / input_path.name
    return input_path.with_name(f"{input_path.stem}.keywords.jsonl")


def main() -> int:
    args = parse_args()
    inputs = _resolve_inputs(args.input)
    if not inputs:
        print("[Keywords] No input files provided.", file=sys.stderr)
        return 1
    if args.output and len(inputs) > 1:
        print("[Keywords] --output requires a single input.", file=sys.stderr)
        return 1

    total = 0
    updated = 0
    skipped_existing = 0
    missing_text = 0
    keyword_field = str(args.keyword_field or "keywords").strip() or "keywords"
    max_keywords = max(1, int(args.max_keywords))
    min_chars = max(0, int(args.min_chars))

    for input_path in inputs:
        output_path = _derive_output_path(
            input_path,
            output=args.output,
            output_dir=args.output_dir,
            in_place=args.in_place,
        )
        tmp_path = output_path.with_suffix(".tmp") if output_path == input_path else output_path
        if not args.dry_run:
            output_path.parent.mkdir(parents=True, exist_ok=True)

        with (tmp_path.open("w", encoding="utf-8") if not args.dry_run else open(os.devnull, "w")) as out:
            for payload, raw in _load_jsonl(input_path):
                total += 1
                existing = payload.get(keyword_field)
                if existing and not args.overwrite:
                    skipped_existing += 1
                    if not args.dry_run:
                        out.write(raw + "\n")
                    continue

                text = _extract_text(payload)
                if len(text) < min_chars:
                    missing_text += 1
                    if not args.dry_run:
                        out.write(raw + "\n")
                    continue

                keywords = _extract_keywords(text, max_keywords=max_keywords)
                payload[keyword_field] = keywords
                updated += 1
                if not args.dry_run:
                    out.write(json.dumps(payload, ensure_ascii=False) + "\n")

        if not args.dry_run and output_path == input_path:
            tmp_path.replace(output_path)

    print(
        f"[Keywords] total={total} updated={updated} "
        f"skipped_existing={skipped_existing} missing_text={missing_text}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
