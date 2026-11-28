#!/usr/bin/env python3
"""Add deterministic, source-faithful teaching-unit type metadata."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any


UNIT_TYPES = (
    "definition",
    "mechanism",
    "procedure",
    "comparison",
    "example",
    "counterexample",
    "debugging",
    "design_decision",
    "risk",
    "summary",
    "core_idea",
)


def classify_unit(record: dict[str, Any]) -> str:
    text = " ".join(str(record.get(key) or "") for key in ("instruction", "input", "output", "text")).lower()
    rules = (
        ("debugging", r"\b(debug|debugging|traceback|exception|error|fix|troubleshoot)\b"),
        ("counterexample", r"\b(counterexample|anti[- ]pattern|do not|don't|avoid|wrong)\b"),
        ("comparison", r"\b(compare|comparison|versus|\bvs\.?\b|difference| differs)\b"),
        ("design_decision", r"\b(trade[- ]off|tradeoff|choose|decision|architecture|design)\b"),
        ("risk", r"\b(risk|danger|security|failure|limitation|caveat)\b"),
        ("procedure", r"\b(step|steps|how to|install|configure|create|run|first|then|finally)\b"),
        ("example", r"\b(example|e\.g\.|for instance|sample|illustration)\b"),
        ("mechanism", r"\b(because|how .* works|mechanism|underlying|causes?)\b"),
        ("definition", r"\b(definition|defined as|means|refers to| is a | are a )\b"),
        ("summary", r"\b(summary|summarize|recap|key takeaway|in short)\b"),
    )
    for unit_type, pattern in rules:
        if re.search(pattern, text):
            return unit_type
    return "core_idea"


def process(input_path: Path, output_path: Path, report_path: Path) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    with input_path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                records.append(item)
    counts = Counter()
    pattern_counts = Counter()
    for item in records:
        text = " ".join(str(item.get(key) or "") for key in ("instruction", "input", "output", "text"))
        if re.search(r"\bCore idea\b", text, re.I) and re.search(r"\bWhy it matters\b", text, re.I):
            pattern_counts["core_idea_why_difficulty"] += 1
        unit_type = classify_unit(item)
        counts[unit_type] += 1
        item["teaching_unit_type"] = unit_type
        item["type_classification"] = "deterministic_lexical_v1"
        item["type_facts_added"] = False
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for item in records:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    report = {
        "schema": 1,
        "input": str(input_path),
        "output": str(output_path),
        "input_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
        "records": len(records),
        "type_counts": dict(sorted(counts.items())),
        "existing_core_idea_pattern_count": pattern_counts["core_idea_why_difficulty"],
        "new_facts_added": 0,
        "status": "ok",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(process(args.input, args.output, args.report), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
