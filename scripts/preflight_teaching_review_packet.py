#!/usr/bin/env python3
"""Run a deterministic, non-promoting preflight over a review packet.

This command is a triage aid for human reviewers.  It measures lexical
source support, source/output coverage, truncation, provenance shape, quality
flags, and duplicate output within the packet.  It deliberately never writes
review decisions and never makes a packet eligible for training or release.
The measurements are evidence for review, not semantic truth.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.teaching_unit_quality import content_tokens


SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
SCHEMA = "teaching-unit-review-v1"


def _text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "\n".join(str(item) for item in value if isinstance(item, (str, int, float))).strip()
    return ""


def _record_id(item: dict[str, Any]) -> str:
    return str(item.get("id") or item.get("unit_id") or "").strip()


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _output_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        line = re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+", "", raw).strip()
        if line:
            lines.append(line)
    return lines


def _identity_issues(item: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    for field in ("source_id", "source_file", "source_path", "source_sha256"):
        if not isinstance(item.get(field), str) or not item[field].strip():
            issues.append(f"missing_{field}")
    source_hash = item.get("source_sha256")
    if isinstance(source_hash, str) and source_hash.strip() and not SHA256_RE.fullmatch(source_hash.strip()):
        issues.append("invalid_source_sha256")
    return issues


def inspect_packet(
    packet_path: Path,
    *,
    min_output_support: float = 0.5,
    min_source_coverage: float = 0.75,
) -> dict[str, Any]:
    packet_sha256 = hashlib.sha256(packet_path.read_bytes()).hexdigest()
    payload = json.loads(packet_path.read_text(encoding="utf-8"))
    errors: list[dict[str, Any]] = []
    if not isinstance(payload, dict):
        return {
            "schema": "teaching-unit-review-preflight-v1",
            "packet": str(packet_path),
            "packet_sha256": packet_sha256,
            "status": "invalid",
            "human_review_required": True,
            "promotion": "blocked",
            "errors": [{"kind": "packet_not_object"}],
        }
    if payload.get("schema") != SCHEMA:
        errors.append({"kind": "invalid_schema", "schema": payload.get("schema")})
    items = payload.get("items")
    if not isinstance(items, list):
        errors.append({"kind": "items_not_list"})
        items = []
    if any(not isinstance(item, dict) for item in items):
        errors.append({"kind": "item_not_object"})
        items = [item for item in items if isinstance(item, dict)]

    normalized_ids: set[str] = set()
    output_to_ids: dict[str, list[str]] = defaultdict(list)
    item_reports: list[dict[str, Any]] = []
    risk_counts: Counter[str] = Counter()
    for index, item in enumerate(items):
        record_id = _record_id(item)
        risks: list[str] = []
        if not record_id:
            risks.append("missing_id")
        elif record_id in normalized_ids:
            risks.append("duplicate_id")
        normalized_ids.add(record_id)

        source = _text(item.get("source_excerpt"))
        output = _text(item.get("unit_output"))
        source_tokens = content_tokens(source)
        output_tokens = content_tokens(output)
        supported_tokens = source_tokens & output_tokens
        support_ratio = (
            round(len(supported_tokens) / len(output_tokens), 6)
            if output_tokens
            else None
        )
        source_coverage = (
            round(len(supported_tokens) / len(source_tokens), 6)
            if source_tokens
            else None
        )
        unmatched_lines = [
            line for line in _output_lines(output)
            if _normalize(line) not in _normalize(source)
        ]
        if not source or not output:
            risks.append("missing_content")
        if support_ratio is not None and support_ratio < min_output_support:
            risks.append("weak_output_support")
        if source_coverage is not None and source_coverage < min_source_coverage:
            risks.append("low_source_coverage")
        if unmatched_lines:
            risks.append("unmatched_output_lines")
        if item.get("source_truncated"):
            risks.append("truncated_source_excerpt")
        if item.get("unit_truncated"):
            risks.append("truncated_unit_output")
        quality_flags = [str(flag) for flag in item.get("quality_flags", []) if flag]
        if quality_flags:
            risks.append("existing_quality_flags")
        provenance_issues = _identity_issues(item)
        if provenance_issues:
            risks.append("provenance_shape")

        normalized_output = _normalize(output)
        if normalized_output:
            output_to_ids[normalized_output].append(record_id)
        for risk in risks:
            risk_counts[risk] += 1
        item_reports.append(
            {
                "index": index,
                "id": record_id,
                "control": item.get("control") is True,
                "quality_status": item.get("quality_status"),
                "quality_flags": quality_flags,
                "provenance_issues": provenance_issues,
                "source_chars": len(source),
                "unit_chars": len(output),
                "source_token_count": len(source_tokens),
                "unit_token_count": len(output_tokens),
                "supported_token_count": len(supported_tokens),
                "output_support_ratio": support_ratio,
                "source_coverage_ratio": source_coverage,
                "unmatched_output_lines": unmatched_lines[:20],
                "risks": risks,
                "preflight_status": "review" if risks else "clean",
            }
        )

    duplicate_output_ids: dict[str, list[str]] = {
        text: ids for text, ids in output_to_ids.items() if len(ids) > 1
    }
    for ids in duplicate_output_ids.values():
        for record_id in ids:
            risk_counts["duplicate_output"] += 1
            for item_report in item_reports:
                if item_report["id"] == record_id and "duplicate_output" not in item_report["risks"]:
                    item_report["risks"].append("duplicate_output")
                    item_report["preflight_status"] = "review"

    control_count = sum(item.get("control") is True for item in items)
    pending_count = sum(item.get("review_decision") == "pending" for item in items)
    risk_items = sum(item["preflight_status"] == "review" for item in item_reports)
    return {
        "schema": "teaching-unit-review-preflight-v1",
        "packet": str(packet_path),
        "packet_sha256": packet_sha256,
        "packet_schema": payload.get("schema"),
        "thresholds": {
            "min_output_support": min_output_support,
            "min_source_coverage": min_source_coverage,
        },
        "counts": {
            "items": len(items),
            "controls": control_count,
            "decision_pending": pending_count,
            "risk_items": risk_items,
            "clean_items": len(items) - risk_items,
            "duplicate_output_groups": len(duplicate_output_ids),
        },
        "risk_counts": dict(sorted(risk_counts.items())),
        "duplicate_output_groups": list(duplicate_output_ids.values()),
        "items": item_reports,
        "errors": errors,
        "status": "ok" if not errors else "invalid",
        "human_review_required": True,
        "promotion": "blocked",
        "interpretation": (
            "All measurements are deterministic triage evidence. They do not "
            "establish semantic entailment, factual correctness, completeness, "
            "or reviewer independence; human review remains mandatory."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Review packet JSON")
    parser.add_argument("--report", type=Path, required=True, help="Preflight report JSON")
    parser.add_argument("--min-output-support", type=float, default=0.5)
    parser.add_argument("--min-source-coverage", type=float, default=0.75)
    parser.add_argument(
        "--require-no-risks",
        action="store_true",
        help="Return 2 when any item requires human review; never promotes a packet.",
    )
    args = parser.parse_args(argv)
    if not 0 <= args.min_output_support <= 1 or not 0 <= args.min_source_coverage <= 1:
        parser.error("thresholds must be between 0 and 1")
    try:
        report = inspect_packet(
            args.input,
            min_output_support=args.min_output_support,
            min_source_coverage=args.min_source_coverage,
        )
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    print(json.dumps({"status": report["status"], "counts": report["counts"], "promotion": report["promotion"]}, ensure_ascii=False))
    if report["status"] != "ok":
        return 2
    if args.require_no_risks and report["counts"]["risk_items"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
