#!/usr/bin/env python3
"""Build a bounded, read-only review packet from quality-gated teaching units.

The packet is deliberately a pending work item.  It never changes the source
JSONL or promotes a unit into a training export.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

REVIEW_DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)


def _records(path: Path) -> Iterable[dict[str, Any]]:
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                value = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON at {path}:{line_number}: {exc}") from exc
            if not isinstance(value, dict):
                raise ValueError(f"Expected an object at {path}:{line_number}")
            yield value


def _bounded(value: Any, limit: int) -> str:
    text = value if isinstance(value, str) else ""
    return text if limit <= 0 else text[:limit]


def _severity(flags: list[str]) -> int:
    weights = {
        "review_extractive_fidelity": 100,
        "review_source_incomplete": 95,
        "review_boundary": 90,
        "review_encoding": 80,
        "review_source_noise": 75,
        "review_duplicate": 70,
        "review_near_duplicate": 65,
        "review_short": 60,
        "review_course_meta": 55,
    }
    return max((weights.get(flag, 10) for flag in flags), default=0)


def build(
    input_path: Path,
    output_path: Path,
    *,
    excerpt_chars: int = 700,
    limit: int = 0,
    include_accepted: bool = False,
) -> dict[str, Any]:
    all_records = list(_records(input_path))
    flagged = [
        record
        for record in all_records
        if include_accepted or str(record.get("quality_status") or "") == "review"
    ]
    flagged.sort(
        key=lambda record: (
            -_severity([str(flag) for flag in record.get("quality_flags", []) if flag]),
            str(record.get("source_file") or record.get("source_path") or ""),
            str(record.get("unit_id") or record.get("id") or ""),
        )
    )
    selected = flagged[:limit] if limit > 0 else flagged
    items: list[dict[str, Any]] = []
    seen_ids: Counter[str] = Counter()
    for record in selected:
        record_id = str(record.get("unit_id") or record.get("id") or "")
        if record_id:
            seen_ids[record_id] += 1
        flags = [str(flag) for flag in record.get("quality_flags", []) if flag]
        items.append(
            {
                "id": record_id,
                "source_id": record.get("source_id"),
                "source_file": record.get("source_file"),
                "source_path": record.get("source_path"),
                "source_sha256": record.get("source_sha256"),
                "section": record.get("section"),
                "quality_status": record.get("quality_status"),
                "quality_flags": flags,
                "provenance_flags": record.get("provenance_flags", []),
                "source_excerpt": _bounded(record.get("input"), excerpt_chars),
                "unit_output": _bounded(record.get("output"), excerpt_chars),
                "extractive_evidence": record.get("teaching_unit_extractive_evidence"),
                "lexical_evidence": record.get("teaching_unit_evidence"),
                "review_decision": "pending",
                "review_dimensions": {name: "pending" for name in REVIEW_DIMENSIONS},
                "review_notes": "",
            }
        )

    duplicate_ids = sorted(record_id for record_id, count in seen_ids.items() if count > 1)
    report = {
        "schema": "teaching-unit-review-v1",
        "input": str(input_path),
        "excerpt_chars": excerpt_chars,
        "total_records": len(all_records),
        "flagged_records": len(flagged),
        "packet_items": len(items),
        "limit": limit,
        "include_accepted": include_accepted,
        "duplicate_ids": duplicate_ids,
        "review_dimensions": list(REVIEW_DIMENSIONS),
        "policy": (
            "read-only pending packet; decisions require explicit human review "
            "and do not alter training exports"
        ),
        "items": items,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Quality-gated teaching-unit JSONL")
    parser.add_argument("--output", type=Path, required=True, help="Review packet JSON")
    parser.add_argument("--excerpt-chars", type=int, default=700)
    parser.add_argument("--limit", type=int, default=0, help="Maximum packet items; 0 means all flagged units")
    parser.add_argument("--include-accepted", action="store_true", help="Include accepted units as review items")
    args = parser.parse_args(argv)
    if args.excerpt_chars < 0 or args.limit < 0:
        parser.error("--excerpt-chars and --limit must be non-negative")
    report = build(
        args.input,
        args.output,
        excerpt_chars=args.excerpt_chars,
        limit=args.limit,
        include_accepted=args.include_accepted,
    )
    print(json.dumps({key: report[key] for key in ("total_records", "flagged_records", "packet_items")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
