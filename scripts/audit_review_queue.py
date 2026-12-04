#!/usr/bin/env python3
"""Classify source-fidelity review items without changing dataset decisions."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any


def _source_script(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "source_missing"
    persian = sum(0x0600 <= ord(char) <= 0x06FF for char in text)
    latin = sum(("A" <= char <= "Z") or ("a" <= char <= "z") for char in text)
    if persian > latin:
        return "persian_dominant"
    if latin:
        return "latin_or_code_dominant"
    return "other_or_empty"


def audit(review_report: Path, source_root: Path) -> dict[str, Any]:
    source_report = json.loads(review_report.read_text(encoding="utf-8"))
    counts = Counter()
    items = []
    for item in source_report.get("reviews", []):
        category = str(item.get("category", "unknown"))
        script = _source_script(source_root / str(item.get("source_file", "")))
        counts[f"{category}:{script}"] += 1
        items.append({
            "id": item.get("id"),
            "topic": item.get("topic"),
            "source_file": item.get("source_file"),
            "category": category,
            "source_script": script,
            "recommendation": item.get("recommendation"),
        })
    return {
        "input": str(review_report),
        "source_root": str(source_root),
        "counts": dict(counts),
        "total": len(items),
        "items": items,
        "policy": "classification only; no records promoted, rejected, or modified",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-report", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.review_report, args.source_root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"total": report["total"], "counts": report["counts"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
