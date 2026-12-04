#!/usr/bin/env python3
"""Build a bounded, read-only review packet from quality-gated teaching units.

The packet is deliberately a pending work item.  It never changes the source
JSONL or promotes a unit into a training export.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

REVIEW_DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _records(path: Path) -> Iterable[dict[str, Any]]:
    # Read bytes first so malformed UTF-8 is reported at the exact JSONL
    # boundary.  Replacing invalid bytes would change the evidence while
    # retaining the original file hash, which is unsafe for a review packet.
    with path.open("rb") as handle:
        for line_number, raw_bytes in enumerate(handle, start=1):
            try:
                raw = raw_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError(f"Invalid UTF-8 at {path}:{line_number}: {exc}") from exc
            if not raw.strip():
                continue
            try:
                value = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON at {path}:{line_number}: {exc}") from exc
            if not isinstance(value, dict):
                raise ValueError(f"Expected an object at {path}:{line_number}")
            yield value


def _text_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(str(item) for item in value if isinstance(item, (str, int, float)))
    return ""


def _first_text(record: dict[str, Any], fields: tuple[str, ...]) -> str:
    for field in fields:
        text = _text_value(record.get(field)).strip()
        if text:
            return text
    return ""


def _bounded(value: Any, limit: int) -> str:
    return _bounded_with_flag(value, limit)[0]


def _bounded_with_flag(value: Any, limit: int) -> tuple[str, bool]:
    text = _text_value(value)
    if limit <= 0 or len(text) <= limit:
        return text, False
    return text[:limit], True


def _severity(flags: list[str]) -> int:
    weights = {
        "review_extractive_fidelity": 100,
        "review_source_incomplete": 95,
        "review_incomplete_boundary": 94,
        "review_boundary": 90,
        "review_start_boundary": 89,
        "review_parent_start_boundary": 88,
        "review_parent_end_boundary": 88,
        "review_internal_duplicate": 86,
        "review_encoding": 80,
        "review_source_noise": 75,
        "review_duplicate": 70,
        "review_near_duplicate": 65,
        "review_short": 60,
        "review_course_meta": 55,
    }
    return max((weights.get(flag, 10) for flag in flags), default=0)


def _record_key(record: dict[str, Any]) -> str:
    return str(
        record.get("unit_id")
        or record.get("id")
        or record.get("source_path")
        or record.get("source_file")
        or ""
    ).strip()


def _release_ready(record: dict[str, Any]) -> bool:
    """Return whether an accepted record can enter a release-ready packet."""

    if str(record.get("quality_status") or "").casefold() != "accepted":
        return False
    quality_flags = record.get("quality_flags")
    provenance_flags = record.get("provenance_flags")
    if not isinstance(quality_flags, list) or any(str(flag) for flag in quality_flags if flag):
        return False
    if not isinstance(provenance_flags, list) or any(str(flag) for flag in provenance_flags if flag):
        return False
    if str(record.get("provenance_status") or "").casefold() != "verified":
        return False
    if record.get("output_truncated") is True:
        return False
    if record.get("input_boundary_safe") is False or record.get("output_boundary_safe") is False:
        return False
    if record.get("input_start_boundary_safe") is False or record.get("input_end_boundary_safe") is False:
        return False
    if record.get("source_chunk_start_boundary_safe") is False or record.get("source_chunk_end_boundary_safe") is False:
        return False
    if str(record.get("decision") or "").strip().casefold() in {"drop", "reject", "rejected"}:
        return False
    for field in ("unit_id", "source_id", "source_file", "source_path", "citation"):
        if not isinstance(record.get(field), str) or not record[field].strip():
            return False
    source_sha256 = record.get("source_sha256")
    if not isinstance(source_sha256, str) or not SHA256_RE.fullmatch(source_sha256.strip()):
        return False
    output = _first_text(
        record,
        ("output", "unit_output", "core_idea", "why_it_matters", "key_points", "facts", "text"),
    )
    if not output:
        return False
    return bool(_record_key(record))


def _stratified_select(records: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Select deterministically across primary quality/status strata."""

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        flags = [str(flag) for flag in record.get("quality_flags", []) if flag]
        stratum = flags[0] if flags else str(record.get("quality_status") or "unclassified")
        groups[stratum].append(record)
    for values in groups.values():
        values.sort(
            key=lambda record: (
                str(record.get("source_file") or record.get("source_path") or ""),
                _record_key(record),
            )
        )
    selected: list[dict[str, Any]] = []
    ordered_groups = sorted(groups)
    while len(selected) < limit and ordered_groups:
        next_groups: list[str] = []
        for stratum in ordered_groups:
            values = groups[stratum]
            if values:
                selected.append(values.pop(0))
                if len(selected) >= limit:
                    break
            if values:
                next_groups.append(stratum)
        ordered_groups = next_groups
    return selected


def build(
    input_path: Path,
    output_path: Path,
    *,
    excerpt_chars: int = 700,
    limit: int = 0,
    include_accepted: bool = False,
    accepted_only: bool = False,
    stratified: bool = False,
    control_count: int = 0,
    negative_control_count: int = 0,
) -> dict[str, Any]:
    all_records = list(_records(input_path))
    input_sha256 = hashlib.sha256(input_path.read_bytes()).hexdigest()
    if accepted_only:
        eligible = [
            record
            for record in all_records
            if _release_ready(record)
        ]
    else:
        eligible = [
            record
            for record in all_records
            if include_accepted or str(record.get("quality_status") or "").casefold() == "review"
        ]
    flagged = list(eligible)
    flagged.sort(
        key=lambda record: (
            -_severity([str(flag) for flag in record.get("quality_flags", []) if flag]),
            str(record.get("source_file") or record.get("source_path") or ""),
            str(record.get("unit_id") or record.get("id") or ""),
        )
    )
    control_records: list[dict[str, Any]] = []
    if control_count:
        accepted = [
            record
            for record in all_records
            if _release_ready(record)
        ]
        accepted.sort(
            key=lambda record: (
                str(record.get("source_file") or record.get("source_path") or ""),
                _record_key(record),
            )
        )
        control_records = accepted[:control_count]
        if len(control_records) < control_count:
            raise ValueError(
                f"Requested {control_count} accepted controls, found only {len(control_records)}"
            )
    negative_candidates = [
        record
        for record in all_records
        if str(record.get("quality_status") or "").casefold() == "review"
    ]
    negative_candidates.sort(
        key=lambda record: (
            -_severity([str(flag) for flag in record.get("quality_flags", []) if flag]),
            str(record.get("source_file") or record.get("source_path") or ""),
            _record_key(record),
        )
    )
    if negative_control_count:
        negative_controls = (
            _stratified_select(negative_candidates, negative_control_count)
            if stratified
            else negative_candidates[:negative_control_count]
        )
        if len(negative_controls) < negative_control_count:
            raise ValueError(
                f"Requested {negative_control_count} negative controls, found only {len(negative_controls)}"
            )
    else:
        negative_controls = []
    control_records.extend(negative_controls)
    control_ids = {_record_key(record) for record in control_records}
    candidates = [record for record in flagged if _record_key(record) not in control_ids]
    if stratified:
        review_limit = max(0, limit - len(control_records)) if limit > 0 else 0
        selected_review = _stratified_select(candidates, review_limit) if limit > 0 else _stratified_select(candidates, len(candidates))
    else:
        review_limit = max(0, limit - len(control_records)) if limit > 0 else 0
        selected_review = candidates[:review_limit] if limit > 0 else candidates
    selected = control_records + selected_review
    items: list[dict[str, Any]] = []
    seen_ids: Counter[str] = Counter()
    for record in selected:
        record_id = _record_key(record)
        if not record_id:
            raise ValueError("Selected teaching-unit record has no stable id")
        seen_ids[record_id] += 1
        flags = [str(flag) for flag in record.get("quality_flags", []) if flag]
        source_text, source_truncated = _bounded_with_flag(
            _first_text(record, ("input", "source_excerpt", "source_text", "text")),
            excerpt_chars,
        )
        unit_text, unit_truncated = _bounded_with_flag(
            _first_text(record, ("output", "core_idea", "why_it_matters", "key_points", "facts", "text")),
            excerpt_chars,
        )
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
                "source_excerpt": source_text,
                "unit_output": unit_text,
                "source_truncated": source_truncated,
                "unit_truncated": unit_truncated,
                "extractive_evidence": record.get("teaching_unit_extractive_evidence"),
                "lexical_evidence": record.get("teaching_unit_evidence"),
                "review_decision": "pending",
                "review_dimensions": {name: "pending" for name in REVIEW_DIMENSIONS},
                "review_notes": "",
                "control": record_id in control_ids,
                "sample_role": "control" if record_id in control_ids else "review",
            }
        )

    duplicate_ids = sorted(record_id for record_id, count in seen_ids.items() if count > 1)
    if duplicate_ids:
        raise ValueError(f"Selected packet contains duplicate ids: {duplicate_ids[:5]}")
    report = {
        "schema": "teaching-unit-review-v1",
        "input": str(input_path),
        "input_sha256": input_sha256,
        "excerpt_chars": excerpt_chars,
        "total_records": len(all_records),
        "flagged_records": len(flagged),
        "packet_items": len(items),
        "limit": limit,
        "include_accepted": include_accepted,
        "accepted_only": accepted_only,
        "stratified": stratified,
        "control_count_requested": control_count,
        "negative_control_count_requested": negative_control_count,
        "control_items": sum(1 for item in items if item["control"]),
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
    parser.add_argument(
        "--accepted-only",
        action="store_true",
        help="Use only quality_status=accepted units for non-control review items (release-ready packet)",
    )
    parser.add_argument(
        "--stratified",
        action="store_true",
        help="Round-robin across quality/status strata instead of severity order",
    )
    parser.add_argument(
        "--control-count",
        type=int,
        default=0,
        help="Reserve this many deterministic accepted controls (use with --limit)",
    )
    parser.add_argument(
        "--negative-control-count",
        type=int,
        default=0,
        help="Reserve this many quality_status=review controls with expected negative labels",
    )
    args = parser.parse_args(argv)
    if (
        args.excerpt_chars < 0
        or args.limit < 0
        or args.control_count < 0
        or args.negative_control_count < 0
    ):
        parser.error(
            "--excerpt-chars, --limit, --control-count, and --negative-control-count "
            "must be non-negative"
        )
    if (args.control_count or args.negative_control_count) and not args.limit:
        parser.error("control counts require a positive --limit")
    if args.control_count + args.negative_control_count > args.limit:
        parser.error("the total control count cannot exceed --limit")
    try:
        report = build(
            args.input,
            args.output,
            excerpt_chars=args.excerpt_chars,
            limit=args.limit,
            include_accepted=args.include_accepted,
            accepted_only=args.accepted_only,
            stratified=args.stratified,
            control_count=args.control_count,
            negative_control_count=args.negative_control_count,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({key: report[key] for key in ("total_records", "flagged_records", "packet_items")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
