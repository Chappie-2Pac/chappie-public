#!/usr/bin/env python3
"""Validate review decisions before a packet can be considered resolved."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

ALLOWED_DECISIONS = {"pending", "retain", "reject", "repair"}


def validate(path: Path, require_resolved: bool = False) -> dict[str, Any]:
    packet = json.loads(path.read_text(encoding="utf-8"))
    counts = Counter()
    errors: list[dict[str, Any]] = []
    items = packet.get("items")
    if not isinstance(items, list):
        return {"input": str(path), "status": "review", "counts": {}, "errors": [{"kind": "items_not_list"}]}
    ids: set[str] = set()
    for index, item in enumerate(items):
        counts["items"] += 1
        if not isinstance(item, dict):
            errors.append({"index": index, "kind": "item_not_object"})
            continue
        record_id = str(item.get("id", ""))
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
