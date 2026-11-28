#!/usr/bin/env python3
"""Read-only quality report for teaching-unit JSONL files.

This deliberately reports suspected damage instead of deleting records. Repair belongs in a
separate, reviewable step so a curator can compare the original and repaired material.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


TRAILING_MARKER_RE = re.compile(r"(?:\.\.\.|…|\[(?:cut|truncated|abgeschnitten)\])\s*$", re.I)
TOKEN_RE = re.compile(r"[\w][\w'-]{2,}", re.UNICODE)
STOPWORDS = {"and", "the", "with", "from", "that", "this", "der", "die", "das", "und", "für", "ein", "eine"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate teaching-unit JSONL without modifying it.")
    parser.add_argument("--input", required=True, help="Teaching-unit JSONL")
    parser.add_argument("--report", required=True, help="JSON report output")
    parser.add_argument("--source-root", help="Optional local root for source-file checks")
    parser.add_argument("--min-source-overlap", type=float, default=0.08)
    return parser.parse_args()


def _tokens(text: str) -> set[str]:
    return {token.lower() for token in TOKEN_RE.findall(text) if token.lower() not in STOPWORDS}


def _source_text(record: dict[str, Any], source_root: Path | None) -> tuple[str, str | None, str | None]:
    inline = record.get("source_text") or record.get("source_content")
    if isinstance(inline, str) and inline.strip():
        return inline, None, None
    raw_path = record.get("source_path") or record.get("source")
    if isinstance(raw_path, dict):
        raw_path = raw_path.get("path") or raw_path.get("file")
    if not isinstance(raw_path, str) or not raw_path.strip():
        return "", None, "missing_reference"
    if source_root is None:
        return "", raw_path, None
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = candidate if candidate.is_file() else source_root / candidate
    try:
        return candidate.read_text(encoding="utf-8", errors="replace"), str(candidate), None
    except OSError:
        return "", str(candidate), "missing_file"


def _fidelity_review(record: dict[str, Any], source_root: Path | None, min_overlap: float) -> list[str]:
    flags: list[str] = []
    source, resolved_path, source_error = _source_text(record, source_root)
    if source_error == "missing_reference":
        flags.append("review_missing_source")
        return flags
    if source_error == "missing_file":
        flags.append("review_missing_source")
        return flags
    input_text = record.get("input") if isinstance(record.get("input"), str) else ""
    output_text = record.get("output") if isinstance(record.get("output"), str) else record.get("text", "")
    unit_terms = _tokens(f"{input_text} {output_text}")
    source_terms = _tokens(source)
    if source_terms and unit_terms:
        overlap = len(unit_terms & source_terms) / len(unit_terms)
        if overlap < min_overlap:
            flags.append("review_source_overlap")
    if output_text and source and not (_tokens(output_text) & source_terms):
        flags.append("review_unsubstantiated")
    expected_hash = record.get("source_sha256")
    if expected_hash and resolved_path:
        try:
            actual_hash = hashlib.sha256(Path(resolved_path).read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                flags.append("review_source_hash")
        except OSError:
            pass
    return list(dict.fromkeys(flags))


def validate(path: Path, *, source_root: Path | None = None, min_source_overlap: float = 0.08) -> dict[str, Any]:
    counts = Counter()
    ids: Counter[str] = Counter()
    groups: dict[tuple[str, str], list[int]] = defaultdict(list)
    group_totals: dict[tuple[str, str], int] = {}
    lengths: list[int] = []
    errors: list[dict[str, Any]] = []
    fidelity_reviews: list[dict[str, Any]] = []

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, raw in enumerate(handle, start=1):
            if not raw.strip():
                counts["blank_lines"] += 1
                continue
            counts["records"] += 1
            try:
                record = json.loads(raw)
            except json.JSONDecodeError as exc:
                counts["invalid_json"] += 1
                errors.append({"line": line_number, "kind": "invalid_json", "detail": str(exc)})
                continue
            if not isinstance(record, dict):
                counts["invalid_record"] += 1
                errors.append({"line": line_number, "kind": "record_not_object"})
                continue

            if record.get("id"):
                ids[str(record["id"])] += 1
            text_fields = ("text",) if isinstance(record.get("text"), str) else ("instruction", "input", "output")
            missing = [field for field in text_fields if not isinstance(record.get(field), str) or not record[field].strip()]
            if missing:
                counts["missing_required_fields"] += 1
                errors.append({"line": line_number, "kind": "missing_required_fields", "fields": missing})
            input_text = record.get("input") if isinstance(record.get("input"), str) else record.get("text", "")
            output_text = record.get("output") if isinstance(record.get("output"), str) else record.get("text", "")
            lengths.append(len(input_text))
            if TRAILING_MARKER_RE.search(input_text) or TRAILING_MARKER_RE.search(output_text):
                counts["trailing_cut_markers"] += 1
            if record.get("output_truncated") is True:
                counts["declared_output_truncation"] += 1
            if "text" not in record and record.get("input_boundary_safe") is not True:
                counts["missing_input_boundary_metadata"] += 1
            if record.get("chunk_index") and record.get("chunk_total"):
                group = (str(record.get("source", "")), str(record.get("section", "")))
                groups[group].append(int(record["chunk_index"]))
                group_totals[group] = max(group_totals.get(group, 0), int(record["chunk_total"]))
            fidelity_flags = _fidelity_review(record, source_root, min_source_overlap)
            if fidelity_flags:
                for flag in fidelity_flags:
                    counts[flag] += 1
                fidelity_reviews.append({"line": line_number, "id": record.get("id"), "flags": fidelity_flags})

    duplicate_ids = sorted(key for key, count in ids.items() if count > 1)
    incomplete_groups = []
    for (source, section), indices in groups.items():
        expected = set(range(1, group_totals.get((source, section), max(indices)) + 1))
        missing = sorted(expected - set(indices))
        if missing:
            incomplete_groups.append({"source": source, "section": section, "missing_indices": missing})

    counts["duplicate_ids"] = len(duplicate_ids)
    counts["incomplete_chunk_groups"] = len(incomplete_groups)
    review_flags = {
        "trailing_cut_markers",
        "missing_required_fields",
        "invalid_json",
        "invalid_record",
        "missing_input_boundary_metadata",
        "review_missing_source",
        "review_source_overlap",
        "review_unsubstantiated",
        "review_source_hash",
    }
    needs_review = bool(errors or duplicate_ids or incomplete_groups or any(counts[key] for key in review_flags))
    report = {
        "input": str(path),
        "counts": dict(counts),
        "input_length": {
            "min": min(lengths) if lengths else 0,
            "max": max(lengths) if lengths else 0,
            "average": round(sum(lengths) / len(lengths), 2) if lengths else 0,
        },
        "duplicate_ids": duplicate_ids[:100],
        "incomplete_chunk_groups": incomplete_groups[:100],
        "errors": errors[:100],
        "source_fidelity_reviews": fidelity_reviews[:100],
        "status": "review" if needs_review else "ok",
    }
    return report


def main() -> None:
    args = parse_args()
    report = validate(
        Path(args.input),
        source_root=Path(args.source_root) if args.source_root else None,
        min_source_overlap=args.min_source_overlap,
    )
    output = Path(args.report)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "counts": report["counts"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
