#!/usr/bin/env python3
"""
Quality gate for JSONL training datasets.
"""

from __future__ import annotations

import argparse
import json
import hashlib
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Iterable, Optional

try:  # direct script execution
    from teaching_unit_quality import (
        DEFAULT_MIN_OUTPUT_SUPPORT,
        DEFAULT_MIN_SOURCE_COVERAGE,
        INTERNAL_DUPLICATE_NGRAM_SIZE,
        course_meta_flags,
        extractive_source_coverage,
        incomplete_boundary_flags,
        internal_duplicate_flags,
        output_grounding_flags,
        quality_text_for_record,
    )
except ImportError:  # package import from the repository root
    from .teaching_unit_quality import (
        DEFAULT_MIN_OUTPUT_SUPPORT,
        DEFAULT_MIN_SOURCE_COVERAGE,
        INTERNAL_DUPLICATE_NGRAM_SIZE,
        course_meta_flags,
        extractive_source_coverage,
        incomplete_boundary_flags,
        internal_duplicate_flags,
        output_grounding_flags,
        quality_text_for_record,
    )


_SOURCE_INTEGRITY_CACHE: dict[str, list[str]] = {}
_ALLOWED_FORMAT_CONTROLS = frozenset("\n\r\t\f\v")


def _looks_like_technical_latin_token(token: str) -> bool:
    """Recognize common code/product tokens in otherwise non-Latin text."""

    return bool(
        any(char.isupper() for char in token)
        or any(char.isdigit() for char in token)
        or "_" in token
        or "-" in token
    )


def _mixed_script_is_natural_text(text: str, scripts: Counter[str]) -> bool:
    """Return whether mixed scripts likely represent prose, not tech terms.

    A few Latin identifiers such as ``PyTorch`` or ``xavier_uniform_`` are
    expected inside Arabic, Persian, Korean, and similar technical material.
    Keep the conservative mixed-script flag for ordinary prose (including the
    existing ``English текст`` control case), while allowing a small minority
    of visibly technical Latin tokens.
    """

    latin = scripts.get("latin", 0)
    non_latin = sum(count for name, count in scripts.items() if name not in {"latin", "other"})
    if latin <= 0 or non_latin <= 0:
        return False
    latin_tokens = re.findall(r"[A-Za-z][A-Za-z0-9_+-]*", text)
    technical_tokens = [token for token in latin_tokens if _looks_like_technical_latin_token(token)]
    return bool(
        latin < non_latin
        and technical_tokens
        and len(technical_tokens) >= max(1, len(latin_tokens) // 3)
    )


def _source_integrity_flags(item: dict) -> list[str]:
    """Detect corruption anywhere in a referenced source file.

    Checking only the current excerpt lets NUL/OCR damage outside the selected
    window pass unnoticed.  The scan is cached per path because a source can
    produce many teaching units.  Expected PDF form-feed/page-break characters
    are not treated as corruption.
    """

    source = item.get("source_path") or item.get("source_file") or item.get("source")
    if isinstance(source, dict):
        source = source.get("path") or source.get("file")
    if not isinstance(source, str) or not source.strip():
        return []
    path = Path(source).expanduser()
    key = str(path)
    if key in _SOURCE_INTEGRITY_CACHE:
        return list(_SOURCE_INTEGRITY_CACHE[key])
    flags: list[str] = []
    try:
        with path.open("rb") as handle:
            first = handle.read(3)
            # A UTF-8 BOM at byte zero is a valid file marker and is removed
            # by the source reader.  Only NULs or replacement bytes are source
            # corruption; treating every BOM as a review defect made clean
            # files look unsafe and inflated the human queue.
            carry = b"" if first == b"\xef\xbb\xbf" else first
            if b"\x00" in carry or b"\xef\xbf\xbd" in carry:
                flags.append("review_source_encoding")
            while True:
                block = handle.read(1024 * 1024)
                if not block:
                    break
                scan = carry + block
                if b"\x00" in scan or b"\xef\xbf\xbd" in scan:
                    flags.append("review_source_encoding")
                    break
                carry = scan[-2:]
    except OSError:
        flags = []
    flags = list(dict.fromkeys(flags))
    _SOURCE_INTEGRITY_CACHE[key] = flags
    return list(flags)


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
        help=(
            "Use dataset-provided keywords field for filtering; records with "
            "too few hits are excluded and records without keywords go to review"
        ),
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
    parser.add_argument(
        "--near-duplicate-threshold",
        type=float,
        default=0.85,
        help="Token-Jaccard threshold for review-only near-duplicate marking",
    )
    parser.add_argument(
        "--no-near-duplicate",
        action="store_true",
        help="Disable review-only near-duplicate detection",
    )
    parser.add_argument(
        "--min-output-support",
        type=float,
        default=DEFAULT_MIN_OUTPUT_SUPPORT,
        help=(
            "Minimum unique output-token support from input/source before review "
            "(teaching units; lexical evidence only)"
        ),
    )
    parser.add_argument(
        "--min-source-coverage",
        type=float,
        default=DEFAULT_MIN_SOURCE_COVERAGE,
        help=(
            "Minimum source-token coverage for deterministic extractive units; "
            "the check applies only when builder provenance markers are present"
        ),
    )
    return parser.parse_args()


def load_jsonl(path: Path) -> Iterable[object]:
    # Invalid UTF-8 is input corruption, not content that may be silently
    # discarded.  Failing closed keeps record alignment and provenance
    # trustworthy; source extraction has already quarantined replacement
    # characters before this gate is normally reached.
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                yield None


def extract_text(item: dict) -> Optional[str]:
    if not isinstance(item, dict):
        return None
    for key in ("text", "input", "output", "content", "instruction"):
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


def _token_set(text: str) -> set[str]:
    return set(normalize(text).split())


def classify_text(text: str) -> tuple[str, float, list[str]]:
    scripts = Counter()
    for char in text:
        if not char.isalpha():
            continue
        name = unicodedata.name(char, "")
        if "CYRILLIC" in name:
            scripts["cyrillic"] += 1
        elif "ARABIC" in name:
            scripts["arabic"] += 1
        elif "GREEK" in name:
            scripts["greek"] += 1
        elif "LATIN" in name:
            scripts["latin"] += 1
        else:
            scripts["other"] += 1
    major = [name for name, count in scripts.items() if count >= 3]
    language_class = "mixed_scripts" if len(major) > 1 else (major[0] if major else "unknown")
    visible = sum(1 for char in text if not char.isspace())
    density = sum(1 for char in text if char.isalnum()) / visible if visible else 0.0
    flags: list[str] = []
    controls = [
        char
        for char in text
        if unicodedata.category(char) == "Cc" and char not in _ALLOWED_FORMAT_CONTROLS
    ]
    if "\ufffd" in text or "\ufeff" in text or controls:
        flags.append("review_encoding")
    if len(text) >= 40 and density < 0.35:
        flags.append("review_source_noise")
    if language_class == "mixed_scripts" and not _mixed_script_is_natural_text(text, scripts):
        flags.append("review_source_noise")
    if re.search(r"(?:\b\w\s){8,}\w", text):
        flags.append("review_source_noise")
    return language_class, round(density, 6), list(dict.fromkeys(flags))


def find_near_duplicates(items: list[object], threshold: float) -> tuple[set[int], list[dict]]:
    """Return indices/pairs for similar, but not exactly identical, text.

    The old implementation compared every pair.  That made a realistic
    multi-thousand-unit corpus effectively unusable.  Candidate pairs are now
    blocked through low-frequency content tokens.  A pair with Jaccard
    similarity at or above the configured threshold necessarily shares tokens,
    so this preserves the useful duplicate signal while avoiding unrelated
    all-pairs work.
    """
    candidates: list[tuple[int, set[str], str]] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        text = quality_text_for_record(item)
        if text:
            normalized = normalize(text)
            candidates.append((index, _token_set(text), normalized))
    flagged: set[int] = set()
    pairs: list[dict] = []
    if len(candidates) <= 256:
        candidate_neighbors = {
            index: set(range(len(candidates))) - {index}
            for index in range(len(candidates))
        }
    else:
        # MinHash locality-sensitive blocking keeps exact Jaccard verification
        # while avoiding the quadratic candidate explosion caused by common
        # words.  With 24 signatures in six bands of four, a pair with a
        # Jaccard score around the default .85 has a very high chance of
        # sharing at least one block.  The final decision remains exact.
        signature_size = 24
        band_size = 4
        mask = (1 << 64) - 1
        multiplier = 0x9E3779B185EBCA87
        offset = 0xD1B54A32D192ED03

        def signature(tokens: set[str]) -> tuple[int, ...]:
            values = [mask] * signature_size
            for token in tokens:
                token_hash = int.from_bytes(
                    hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(),
                    "little",
                )
                for seed in range(signature_size):
                    mixed = (token_hash ^ ((seed + 1) * multiplier + offset)) & mask
                    if mixed < values[seed]:
                        values[seed] = mixed
            return tuple(values)

        blocks: dict[tuple[int, ...], list[int]] = {}
        signatures = [signature(tokens) for _index, tokens, _normalized in candidates]
        for index, values in enumerate(signatures):
            for start in range(0, signature_size, band_size):
                key = values[start : start + band_size]
                blocks.setdefault(key, []).append(index)

        max_block_size = 512
        candidate_neighbors = {}
        for index, values in enumerate(signatures):
            neighbors: set[int] = set()
            for start in range(0, signature_size, band_size):
                postings = blocks.get(values[start : start + band_size], [])
                if len(postings) <= max_block_size:
                    neighbors.update(postings)
            neighbors.discard(index)
            candidate_neighbors[index] = neighbors

    for left, (left_index, left_tokens, left_normalized) in enumerate(candidates):
        if not left_tokens:
            continue
        for right in sorted(candidate_neighbors.get(left, set())):
            if right <= left:
                continue
            right_index, right_tokens, right_normalized = candidates[right]
            if left_normalized == right_normalized or not right_tokens:
                continue
            left_item = items[left_index]
            right_item = items[right_index]
            if isinstance(left_item, dict) and isinstance(right_item, dict):
                left_source = left_item.get("source_path") or left_item.get("source_file")
                right_source = right_item.get("source_path") or right_item.get("source_file")
                left_chunk = left_item.get("chunk_index")
                right_chunk = right_item.get("chunk_index")
                if (
                    left_source
                    and left_source == right_source
                    and isinstance(left_chunk, int)
                    and isinstance(right_chunk, int)
                    and abs(left_chunk - right_chunk) <= 1
                ):
                    continue
            score = len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
            if score >= threshold:
                flagged.update((left_index, right_index))
                pairs.append({"left_index": left_index, "right_index": right_index, "token_jaccard": round(score, 6)})
    return flagged, pairs


def _review_flags(
    item: dict,
    text: str,
    args: argparse.Namespace,
    *,
    duplicate: bool,
    language: Optional[str],
    min_output_support: float = DEFAULT_MIN_OUTPUT_SUPPORT,
    grounding_flags: Optional[list[str]] = None,
) -> list[str]:
    flags: list[str] = []
    if len(text) < args.min_chars:
        structured_curated = (
            item.get("type") == "curated"
            and re.search(r"\bTopic:\s*.+\bCore idea:\s*", text, re.I | re.S)
        )
        flags.append("info_short_structured" if structured_curated else "review_short")
    if args.max_chars > 0 and len(text) > args.max_chars:
        flags.append("review_boundary")
    if duplicate:
        flags.append("review_duplicate")
    boundary_metadata_missing = (
        "input" in item and item.get("input_boundary_safe") is not True
    )
    if item.get("output_truncated") is True or boundary_metadata_missing:
        flags.append("review_boundary")
    if item.get("input_start_boundary_safe") is False:
        flags.append("review_start_boundary")
    if item.get("source_chunk_start_boundary_safe") is False:
        flags.append("review_parent_start_boundary")
    if item.get("source_chunk_end_boundary_safe") is False:
        flags.append("review_parent_end_boundary")
    flags.extend(course_meta_flags(text))
    if any(marker in text for marker in ("\ufffd", "\ufeff", "\x00")):
        flags.append("review_encoding")
    if language and args.lang:
        allowed = {value.strip().lower() for value in args.lang.split(",") if value.strip()}
        if language not in allowed:
            flags.append("review_source_noise")
    if grounding_flags is None:
        grounding_flags, _evidence = output_grounding_flags(
            item,
            min_support=min_output_support,
        )
    flags.extend(grounding_flags)
    return list(dict.fromkeys(flags))


def _provenance_flags(item: dict) -> list[str]:
    """Keep provenance findings separate from content-quality findings."""
    flags: list[str] = []
    source = item.get("source_path") or item.get("source")
    if isinstance(source, dict):
        source = source.get("path") or source.get("file")
    if not source:
        flags.append("review_missing_source")
    if item.get("type") == "text_chunk" and not {
        "char_start",
        "char_end",
        "chunk_index",
        "chunk_total",
    }.issubset(item):
        flags.append("review_missing_chunk_metadata")
    return flags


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

    items = list(load_jsonl(input_path))
    duplicate_counts = Counter(
        sha1(normalize(text))
        for item in items
        if isinstance(item, dict) and (text := quality_text_for_record(item)) and not args.no_dedup
    )
    near_duplicate_indices, near_duplicate_pairs = (
        find_near_duplicates(items, args.near_duplicate_threshold)
        if not args.no_near_duplicate
        else (set(), [])
    )
    stats = {
        "total": 0,
        "kept": 0,
        "accepted": 0,
        "review": 0,
        "rejected": 0,
        "dropped_short": 0,
        "dropped_long": 0,
        "dropped_duplicate": 0,
        "dropped_language": 0,
        "dropped_keyword": 0,
        "rejected_empty": 0,
        "rejected_invalid": 0,
        "review_flag_counts": {},
        "info_flag_counts": {},
        "provenance_review": 0,
        "provenance_flag_counts": {},
        "near_duplicate_pairs": len(near_duplicate_pairs),
        "near_duplicate_examples": near_duplicate_pairs[:100],
        "language_counts": {},
        "classified_language_counts": {},
        "langdetect_available": bool(detect_lang),
        "keywords_from_dataset": bool(args.keywords_from_dataset),
        "keyword_field": args.keyword_field if args.keywords_from_dataset else None,
        "keyword_min_hits": args.keyword_min_hits if args.keywords_from_dataset else None,
        "keyword_records": 0,
        "keyword_missing": 0,
        "teaching_unit_evidence_checked": 0,
        "teaching_unit_evidence_review": 0,
        "teaching_unit_evidence_method": "lexical_unique_token_support",
        "teaching_unit_evidence_min_support": args.min_output_support,
        "teaching_unit_extractive_checked": 0,
        "teaching_unit_extractive_review": 0,
        "teaching_unit_extractive_method": "deterministic_extractive_source_coverage",
        "teaching_unit_extractive_min_source_coverage": args.min_source_coverage,
        "teaching_unit_internal_duplicate_checked": 0,
        "teaching_unit_internal_duplicate_review": 0,
        "teaching_unit_internal_duplicate_method": "ordered_internal_duplicate_ngram",
        "teaching_unit_internal_duplicate_ngram_size": INTERNAL_DUPLICATE_NGRAM_SIZE,
        "teaching_unit_boundary_checked": 0,
        "teaching_unit_boundary_review": 0,
        "teaching_unit_boundary_method": "terminal_clause_boundary_check",
    }

    with output_path.open("w", encoding="utf-8") as out:
        for item_index, item in enumerate(items):
            stats["total"] += 1
            if not isinstance(item, dict):
                stats["rejected_invalid"] += 1
                stats["rejected"] += 1
                continue
            text = quality_text_for_record(item)
            if not text:
                stats["rejected_empty"] += 1
                stats["rejected"] += 1
                continue

            length = len(text)
            if length < args.min_chars:
                stats["dropped_short"] += 1
            if args.max_chars > 0 and length > args.max_chars:
                stats["dropped_long"] += 1

            if args.keywords_from_dataset and args.keyword_min_hits > 0:
                keyword_metadata_missing = False
                keywords = normalize_keywords(item.get(args.keyword_field))
                if keywords:
                    stats["keyword_records"] += 1
                    hits = count_keyword_hits(text, keywords)
                    if hits < args.keyword_min_hits:
                        stats["dropped_keyword"] += 1
                        # A dataset keyword filter is an explicit inclusion
                        # contract.  Counting a mismatch while still writing
                        # the record made the option silently ineffective and
                        # could promote unrelated material.
                        continue
                else:
                    stats["keyword_missing"] += 1
                    # Missing metadata is not evidence that the unit matches;
                    # keep it visible, but fail closed until an operator adds
                    # or reviews the keywords.
                    keyword_metadata_missing = True
            else:
                keyword_metadata_missing = False

            if detect_lang:
                try:
                    lang = detect_lang(text)
                except Exception:
                    lang = "unknown"
                stats["language_counts"][lang] = stats["language_counts"].get(lang, 0) + 1
                if languages and lang not in languages:
                    stats["dropped_language"] += 1
            duplicate = bool(not args.no_dedup and duplicate_counts[sha1(normalize(text))] > 1)
            near_duplicate = item_index in near_duplicate_indices
            language_class, alphanumeric_density, classification_flags = classify_text(text)
            _grounding_flags, grounding_evidence = output_grounding_flags(
                item,
                min_support=args.min_output_support,
            )
            extractive_flags, extractive_evidence = extractive_source_coverage(
                item,
                min_source_coverage=args.min_source_coverage,
            )
            internal_duplicate_review_flags, internal_duplicate_evidence = internal_duplicate_flags(
                item,
            )
            boundary_review_flags, boundary_evidence = incomplete_boundary_flags(item)
            flags = _review_flags(
                item,
                text,
                args,
                duplicate=duplicate,
                language=lang if detect_lang else None,
                min_output_support=args.min_output_support,
                grounding_flags=_grounding_flags,
            )
            if near_duplicate:
                flags.append("review_near_duplicate")
                flags = list(dict.fromkeys(flags))
            flags.extend(flag for flag in classification_flags if flag not in flags)
            flags.extend(flag for flag in extractive_flags if flag not in flags)
            flags.extend(
                flag for flag in internal_duplicate_review_flags if flag not in flags
            )
            flags.extend(flag for flag in boundary_review_flags if flag not in flags)
            flags.extend(flag for flag in _source_integrity_flags(item) if flag not in flags)
            if keyword_metadata_missing and "review_keyword_missing" not in flags:
                flags.append("review_keyword_missing")
            provenance_flags = _provenance_flags(item)
            item = dict(item)
            if grounding_evidence["applicable"]:
                stats["teaching_unit_evidence_checked"] += 1
                if _grounding_flags:
                    stats["teaching_unit_evidence_review"] += 1
                item["teaching_unit_evidence"] = grounding_evidence
            if extractive_evidence["applicable"]:
                stats["teaching_unit_extractive_checked"] += 1
                if extractive_flags:
                    stats["teaching_unit_extractive_review"] += 1
                item["teaching_unit_extractive_evidence"] = extractive_evidence
            if internal_duplicate_evidence["applicable"]:
                stats["teaching_unit_internal_duplicate_checked"] += 1
                if internal_duplicate_review_flags:
                    stats["teaching_unit_internal_duplicate_review"] += 1
                item["teaching_unit_internal_duplicate_evidence"] = internal_duplicate_evidence
            if boundary_evidence["applicable"]:
                stats["teaching_unit_boundary_checked"] += 1
                if boundary_review_flags:
                    stats["teaching_unit_boundary_review"] += 1
                item["teaching_unit_boundary_evidence"] = boundary_evidence
            item["quality_flags"] = flags
            review_flags = [flag for flag in flags if not flag.startswith("info_")]
            item["quality_status"] = "review" if review_flags else "accepted"
            item["provenance_flags"] = provenance_flags
            item["provenance_status"] = "review" if provenance_flags else "verified"
            item["language_classification"] = language_class
            item["alphanumeric_density"] = alphanumeric_density
            stats["classified_language_counts"][language_class] = stats["classified_language_counts"].get(language_class, 0) + 1
            if review_flags:
                stats["review"] += 1
                for flag in review_flags:
                    stats["review_flag_counts"][flag] = stats["review_flag_counts"].get(flag, 0) + 1
            else:
                stats["accepted"] += 1
            for flag in flags:
                if flag.startswith("info_"):
                    stats["info_flag_counts"][flag] = stats["info_flag_counts"].get(flag, 0) + 1
            if provenance_flags:
                stats["provenance_review"] += 1
                for flag in provenance_flags:
                    stats["provenance_flag_counts"][flag] = stats["provenance_flag_counts"].get(flag, 0) + 1

            out.write(json.dumps(item, ensure_ascii=False) + "\n")
            stats["kept"] += 1

    stats["semantic_validation"] = {
        "performed": False,
        "lexical_evidence_check": True,
        "min_output_support": args.min_output_support,
        "extractive_fidelity_check": True,
        "min_source_coverage": args.min_source_coverage,
        "interpretation": (
            "Teaching-unit output/source token coverage and deterministic extractive "
            "line fidelity route weak evidence to review; they do not establish "
            "semantic entailment or factual correctness."
        ),
    }
    report_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Kept: {stats['kept']} / {stats['total']}")
    print(f"Report: {report_path.resolve()}")


if __name__ == "__main__":
    main()
