#!/usr/bin/env python3
"""Audit teaching-unit/source coverage without modifying either input.

This report is deliberately conservative.  It distinguishes source files
that produced at least one unit from files that were skipped because they are
empty, too large, unsupported, or simply produced no unit after section and
minimum-length rules.  It also records structural/provenance metrics and a
deterministic human-review sample; it never presents lexical checks as
semantic truth.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.evaluate_teaching_units import (  # noqa: E402
    MANUAL_REVIEW_RUBRIC,
    _sample_units,
)
from scripts.validate_teaching_units import validate  # noqa: E402


DEFAULT_EXTENSIONS = {".md", ".txt", ".rst", ".pdf"}
DEFAULT_MAX_FILE_BYTES = 8 * 1024 * 1024


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", required=True, type=Path, help="Teaching-unit JSONL")
    parser.add_argument("--source-root", required=True, type=Path, help="Source inventory root")
    parser.add_argument("--report", required=True, type=Path, help="JSON report output")
    parser.add_argument("--max-file-bytes", type=int, default=DEFAULT_MAX_FILE_BYTES)
    parser.add_argument("--min-chars", type=int, default=120)
    parser.add_argument("--sample-size", type=int, default=12)
    parser.add_argument(
        "--manual-review",
        type=Path,
        help="Optional JSON map of sampled unit_id -> decision/dimensions/notes",
    )
    parser.add_argument(
        "--allow-ext",
        action="append",
        help="Additional source extension, repeatable (for example .py)",
    )
    return parser.parse_args(argv)


def _extensions(args: argparse.Namespace) -> set[str]:
    values = set(DEFAULT_EXTENSIONS)
    for raw in args.allow_ext or []:
        value = str(raw).strip().lower()
        if value:
            values.add(value if value.startswith(".") else f".{value}")
    return values


def _iter_units(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    units: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                value = json.loads(raw)
            except json.JSONDecodeError as exc:
                errors.append({"line": line_number, "error": str(exc)})
                continue
            if not isinstance(value, dict):
                errors.append({"line": line_number, "error": "record_not_object"})
                continue
            value.setdefault("_line", line_number)
            units.append(value)
    return units, errors


def _source_name(unit: dict[str, Any]) -> str | None:
    value = unit.get("source_file")
    if not value:
        value = unit.get("source_path") or unit.get("source")
    if isinstance(value, dict):
        value = value.get("file") or value.get("path")
    if not isinstance(value, str) or not value.strip():
        return None
    return Path(value.strip()).name


def _source_value(unit: dict[str, Any]) -> str | None:
    value = unit.get("source_path") or unit.get("source_file") or unit.get("source")
    if isinstance(value, dict):
        value = value.get("path") or value.get("file")
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def _resolve_source_key(
    unit: dict[str, Any],
    source_root: Path,
    inventory_by_relative: dict[str, Path],
    inventory_by_name: dict[str, list[str]],
) -> tuple[str | None, str | None]:
    """Resolve a unit to one inventory-relative path without basename guessing."""

    raw = _source_value(unit)
    if not raw:
        return None, "missing_source_reference"

    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        try:
            relative = candidate.resolve().relative_to(source_root)
        except ValueError:
            return None, "source_outside_inventory"
        key = relative.as_posix()
        return (key, None) if key in inventory_by_relative else (None, "source_not_in_inventory")

    direct = (source_root / candidate).resolve()
    try:
        relative = direct.relative_to(source_root)
    except ValueError:
        return None, "source_outside_inventory"
    direct_key = relative.as_posix()
    if direct_key in inventory_by_relative:
        return direct_key, None

    basename = candidate.name
    matches = inventory_by_name.get(basename, [])
    if len(matches) == 1:
        return matches[0], None
    if len(matches) > 1:
        return None, "ambiguous_source_basename"
    return None, "source_not_in_inventory"


def _file_metadata(path: Path, source_root: Path) -> dict[str, Any]:
    relative = path.relative_to(source_root).as_posix()
    try:
        payload = path.read_bytes()
        size = len(payload)
        digest = hashlib.sha256(payload).hexdigest()
    except OSError as exc:
        return {
            "source": path.name,
            "relative_path": relative,
            "status": "unreadable",
            "reason": str(exc),
        }
    return {
        "source": path.name,
        "relative_path": relative,
        "bytes": size,
        "sha256": digest,
        "suffix": path.suffix.lower(),
    }


def _classify_short_non_teaching_source(text: str) -> str | None:
    """Classify short files that are explicit course/platform stubs.

    These files must remain visible in the audit, but generating a teaching
    unit from a link, a ``Coming Soon`` marker, or a platform housekeeping
    sentence would add noise rather than recover source content.  The
    classifier is intentionally narrow and only runs after the normal
    minimum-length check; unknown short files remain ``below_min_chars``.
    """

    normalized = " ".join(text.split()).casefold()
    if not normalized:
        return None
    if "coming soon" in normalized:
        return "course_placeholder"
    if "filled out due to udemy not allowing deleting" in normalized:
        return "platform_metadata"
    if normalized.endswith("?"):
        return "question_stub"
    pointer_markers = (
        "click here to view the instructional course lab",
        "there is a direct link to access the video",
        "pdf attached to this lecture as a resource",
        "download the code files from resources",
        "please find the resources for section",
        "the excel working file is attached in this section",
        "see the pdf attached in the resources-section",
        "you can download project files from this lecture",
        "please download \"project 4 - marketing campaign app\" source code from this section",
        "source code - downloadable",
    )
    if any(marker in normalized for marker in pointer_markers):
        return "resource_pointer"
    return None


def audit(
    units_path: Path,
    source_root: Path,
    *,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    min_chars: int = 120,
    allowed_extensions: set[str] | None = None,
    sample_size: int = 12,
    manual_review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    units, parse_errors = _iter_units(units_path)
    allowed = allowed_extensions or set(DEFAULT_EXTENSIONS)
    source_root = source_root.expanduser().resolve()
    inventory = sorted(
        (path for path in source_root.rglob("*") if path.is_file()),
        key=lambda path: path.relative_to(source_root).as_posix(),
    ) if source_root.is_dir() else []
    inventory_by_relative = {
        path.relative_to(source_root).as_posix(): path for path in inventory
    }
    inventory_by_name: dict[str, list[str]] = defaultdict(list)
    for relative in inventory_by_relative:
        inventory_by_name[Path(relative).name].append(relative)
    unit_counts: Counter[str] = Counter()
    unit_statuses: dict[str, Counter[str]] = defaultdict(Counter)
    source_reference_issues: Counter[str] = Counter()
    source_reference_examples: list[dict[str, str]] = []
    for unit in units:
        key, issue = _resolve_source_key(
            unit,
            source_root,
            inventory_by_relative,
            inventory_by_name,
        )
        if key:
            unit_counts[key] += 1
            status = str(unit.get("quality_status") or unit.get("decision") or "unclassified")
            unit_statuses[key][status] += 1
        elif issue:
            source_reference_issues[issue] += 1
            if len(source_reference_examples) < 20:
                source_reference_examples.append(
                    {
                        "unit_id": str(unit.get("unit_id") or unit.get("id") or ""),
                        "reference": _source_value(unit) or "",
                        "reason": issue,
                    }
                )

    source_records: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    for path in inventory:
        record = _file_metadata(path, source_root)
        relative = record["relative_path"]
        content_classification: str | None = None
        if relative in unit_counts:
            status = "represented"
            reason = "at_least_one_unit_emitted"
        elif path.suffix.lower() not in allowed:
            status = "skipped"
            reason = "unsupported_extension"
        elif record.get("bytes", 0) > max_file_bytes:
            status = "skipped"
            reason = "file_too_large"
        elif record.get("status") == "unreadable":
            status = "skipped"
            reason = "unreadable"
        else:
            try:
                text = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                text = ""
            status = "skipped"
            if not text:
                reason = "empty_source"
            elif len(text) < min_chars:
                content_classification = _classify_short_non_teaching_source(text)
                reason = (
                    "intentional_non_teaching_stub"
                    if content_classification
                    else "below_min_chars"
                )
            else:
                reason = "no_unit_emitted_after_section_rules"
        record.update(
            {
                "status": status,
                "reason": reason,
                "unit_count": unit_counts.get(relative, 0),
                "unit_statuses": dict(sorted(unit_statuses.get(relative, {}).items())),
                "content_classification": content_classification,
            }
        )
        status_counts[reason] += 1
        source_records.append(record)

    validation_report = validate(
        units_path,
        source_root=source_root,
    )
    provenance_fields = (
        "unit_id",
        "source_id",
        "source_file",
        "source_path",
        "source_sha256",
        "extraction_method",
        "citation",
    )
    provenance_complete = sum(
        all(isinstance(unit.get(field), str) and unit[field].strip() for field in provenance_fields)
        for unit in units
    )
    quality_flags = Counter(
        str(flag)
        for unit in units
        for flag in (unit.get("quality_flags") if isinstance(unit.get("quality_flags"), list) else [])
    )
    represented = sum(1 for item in source_records if item["status"] == "represented")
    total_sources = len(source_records)
    intentional_non_teaching = sum(
        1 for item in source_records if item["reason"] == "intentional_non_teaching_stub"
    )
    content_sources = total_sources - intentional_non_teaching
    sample = _sample_units(units, sample_size)
    manual_review = manual_review if isinstance(manual_review, dict) else {}
    manual_reviewed = 0
    manual_rejected = 0
    manual_pending = 0
    for item in sample:
        decision = manual_review.get(str(item["unit_id"]))
        if not isinstance(decision, dict):
            manual_pending += 1
            continue
        normalized_decision = str(decision.get("decision") or "").strip().lower()
        if normalized_decision not in {"accept", "reject"}:
            manual_pending += 1
            continue
        dimensions = decision.get("dimensions")
        dimension_values = {
            name: str(dimensions.get(name) or "").strip().lower()
            for name in MANUAL_REVIEW_RUBRIC
        } if isinstance(dimensions, dict) else {}
        missing_dimensions = [
            name
            for name in MANUAL_REVIEW_RUBRIC
            if dimension_values.get(name) not in {"pass", "passed", "ok", "fail", "failed", "reject", "rejected"}
        ]
        failed_dimensions = [
            name
            for name in MANUAL_REVIEW_RUBRIC
            if dimension_values.get(name) in {"fail", "failed", "reject", "rejected"}
        ]
        item["review_notes"] = str(decision.get("notes") or "")
        item["review_dimensions"] = dimensions if isinstance(dimensions, dict) else {}
        item["review_missing_dimensions"] = missing_dimensions
        if missing_dimensions:
            item["review_status"] = "pending_dimensions"
            manual_pending += 1
        elif failed_dimensions or normalized_decision == "reject":
            item["review_status"] = "reject"
            manual_rejected += 1
            manual_reviewed += 1
        else:
            item["review_status"] = "accept"
            manual_reviewed += 1
    return {
        "schema_version": 1,
        "input": str(units_path),
        "source_root": source_root.name,
        "source_inventory": {
            "total_sources": total_sources,
            "represented_sources": represented,
            "coverage": round(represented / total_sources, 6) if total_sources else None,
            "intentional_non_teaching_sources": intentional_non_teaching,
            "content_sources": content_sources,
            "content_coverage": round(represented / content_sources, 6) if content_sources else None,
            "status_reasons": dict(sorted(status_counts.items())),
            "unit_reference_issues": dict(sorted(source_reference_issues.items())),
            "unit_reference_issue_examples": source_reference_examples,
            "sources": source_records,
        },
        "units": {
            "records": len(units),
            "parse_errors": parse_errors,
            "provenance_complete": provenance_complete,
            "provenance_complete_ratio": round(provenance_complete / len(units), 6) if units else 0.0,
            "quality_status_counts": dict(Counter(str(unit.get("quality_status") or "unclassified") for unit in units)),
            "quality_flag_counts": dict(sorted(quality_flags.items())),
        },
        "validation": validation_report,
        "manual_review_sample": sample,
        "manual_sample_reviewed": manual_reviewed,
        "manual_sample_rejected": manual_rejected,
        "manual_sample_pending": manual_pending,
        "manual_review_dimensions_required": list(MANUAL_REVIEW_RUBRIC),
        "manual_review_pass": bool(sample) and manual_reviewed == len(sample) and manual_rejected == 0
        if sample
        else True,
        "interpretation": (
            "Source coverage and structural/provenance metrics are deterministic. "
            "The optional review map records explicit rubric decisions for the "
            "sample; no metric or automated decision proves open-ended semantic "
            "correctness."
        ),
        "status": "review" if (
            parse_errors
            or represented < total_sources
            or source_reference_issues
            or validation_report.get("status") != "ok"
            or manual_pending
            or manual_rejected
        ) else "ok",
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report = audit(
        args.units,
        args.source_root,
        max_file_bytes=args.max_file_bytes,
        min_chars=args.min_chars,
        allowed_extensions=_extensions(args),
        sample_size=max(0, args.sample_size),
        manual_review=(
            json.loads(args.manual_review.read_text(encoding="utf-8"))
            if args.manual_review
            else None
        ),
    )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "sources": report["source_inventory"]["total_sources"],
        "represented_sources": report["source_inventory"]["represented_sources"],
        "units": report["units"]["records"],
    }, ensure_ascii=False))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
