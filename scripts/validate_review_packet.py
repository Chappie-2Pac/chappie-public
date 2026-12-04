#!/usr/bin/env python3
"""Validate review decisions before a packet can be considered resolved."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

ALLOWED_DECISIONS = {"pending", "retain", "reject", "repair"}
REVIEW_DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)
ALLOWED_DIMENSIONS = {"pending", "pass", "fail"}


def validate(path: Path, require_resolved: bool = False) -> dict[str, Any]:
    counts = Counter()
    errors: list[dict[str, Any]] = []
    try:
        packet = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "input": str(path),
            "status": "review",
            "counts": {},
            "errors": [{"kind": "invalid_json", "error": str(exc)}],
            "promotion": "blocked",
        }
    if not isinstance(packet, dict):
        return {
            "input": str(path),
            "status": "review",
            "counts": {},
            "errors": [{"kind": "packet_not_object"}],
            "promotion": "blocked",
        }
    if packet.get("schema") != "teaching-unit-review-v1":
        errors.append({"kind": "invalid_schema", "schema": packet.get("schema")})
    items = packet.get("items")
    if not isinstance(items, list):
        return {
            "input": str(path),
            "status": "review",
            "counts": {},
            "errors": [{"kind": "items_not_list"}],
            "promotion": "blocked",
        }
    ids: set[str] = set()
    for index, item in enumerate(items):
        counts["items"] += 1
        if not isinstance(item, dict):
            errors.append({"index": index, "kind": "item_not_object"})
            continue
        record_id = str(item.get("id", "")).strip()
        decision = item.get("review_decision")
        if not record_id:
            errors.append({"index": index, "kind": "missing_id"})
        elif record_id in ids:
            errors.append({"index": index, "id": record_id, "kind": "duplicate_id"})
        else:
            ids.add(record_id)
        if decision not in ALLOWED_DECISIONS:
            errors.append({"index": index, "id": record_id, "kind": "invalid_decision", "decision": decision})
        else:
            counts[f"decision_{decision}"] += 1
        dimensions = item.get("review_dimensions")
        if not isinstance(dimensions, dict):
            errors.append({"index": index, "id": record_id, "kind": "missing_review_dimensions"})
            dimensions = {}
        missing_dimensions = [name for name in REVIEW_DIMENSIONS if name not in dimensions]
        if missing_dimensions:
            errors.append({
                "index": index,
                "id": record_id,
                "kind": "missing_review_dimension_keys",
                "dimensions": missing_dimensions,
            })
        invalid_dimensions = [
            name for name in REVIEW_DIMENSIONS
            if name in dimensions and dimensions[name] not in ALLOWED_DIMENSIONS
        ]
        if invalid_dimensions:
            errors.append({
                "index": index,
                "id": record_id,
                "kind": "invalid_review_dimensions",
                "dimensions": invalid_dimensions,
            })
        pending_dimensions = [
            name for name in REVIEW_DIMENSIONS
            if dimensions.get(name) == "pending"
        ]
        if decision != "pending" and pending_dimensions:
            errors.append({
                "index": index,
                "id": record_id,
                "kind": "resolved_decision_with_pending_dimensions",
                "dimensions": pending_dimensions,
            })
        if decision == "retain" and any(
            dimensions.get(name) == "fail" for name in REVIEW_DIMENSIONS
        ):
            errors.append({"index": index, "id": record_id, "kind": "retain_with_failed_dimension"})
        if decision in {"reject", "repair"} and not any(
            dimensions.get(name) == "fail" for name in REVIEW_DIMENSIONS
        ):
            errors.append({
                "index": index,
                "id": record_id,
                "kind": "reject_without_failed_dimension",
            })
    if require_resolved and counts["decision_pending"]:
        errors.append({"kind": "pending_decisions", "count": counts["decision_pending"]})
    return {
        "input": str(path),
        "counts": dict(counts),
        "errors": errors[:100],
        "status": "ok" if not errors else "review",
        "promotion": "blocked" if errors or counts["decision_pending"] else "eligible_for_separate_review",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--require-resolved", action="store_true")
    args = parser.parse_args()
    report = validate(args.input, args.require_resolved)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "promotion": report["promotion"], "counts": report["counts"]}, ensure_ascii=False))
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
