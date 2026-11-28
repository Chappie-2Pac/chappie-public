#!/usr/bin/env python3
"""Build a bounded, read-only packet for human review of flagged units."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def build(review_report: Path, dataset: Path, output: Path, excerpt_chars: int = 700) -> dict[str, Any]:
    flagged = json.loads(review_report.read_text(encoding="utf-8")).get("reviews", [])
    by_id: dict[str, dict[str, Any]] = {}
    with dataset.open(encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            if raw.strip():
                row = json.loads(raw)
                if row.get("id"):
                    by_id[str(row["id"])] = row
    items = []
    missing = 0
    for item in flagged:
        row = by_id.get(str(item.get("id")))
        if row is None:
            missing += 1
            continue
        source_path = Path(str(row.get("source_path", "")))
        source_excerpt = ""
        if source_path.is_file():
            source_excerpt = source_path.read_text(encoding="utf-8", errors="replace")[:excerpt_chars]
        items.append({
            "id": row.get("id"),
            "topic": row.get("topic"),
            "category": item.get("category"),
            "recommendation": item.get("recommendation"),
            "unit_text": str(row.get("text", ""))[:excerpt_chars],
            "source_file": row.get("source_file"),
            "source_excerpt": source_excerpt,
            "review_decision": "pending",
        })
    report = {
        "schema": 1,
        "review_report": str(review_report),
        "dataset": str(dataset),
        "excerpt_chars": excerpt_chars,
        "total_flagged": len(flagged),
        "packet_items": len(items),
        "missing_dataset_records": missing,
        "policy": "read-only packet; review_decision is pending and does not alter training exports",
        "items": items,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-report", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--excerpt-chars", type=int, default=700)
    args = parser.parse_args()
    report = build(args.review_report, args.dataset, args.output, args.excerpt_chars)
    print(json.dumps({k: report[k] for k in ("total_flagged", "packet_items", "missing_dataset_records")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
