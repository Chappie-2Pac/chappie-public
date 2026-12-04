#!/usr/bin/env python3
"""Validate source files independently before promoting larger batches.

Each source group gets its own repair, validation, quality-gate, independent
check and A/B report.  The input JSONL is never modified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from quality_loops import _run_once, _read


def _safe_name(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._") or "source"
    return f"{name[:100]}-{hashlib.sha1(value.encode('utf-8')).hexdigest()[:10]}"


def _source_key(row: dict) -> str:
    source = row.get("source_path") or row.get("source") or row.get("topic") or "missing-source"
    if isinstance(source, dict):
        source = source.get("path") or source.get("file") or "missing-source"
    return str(source)


def run(input_path: Path, output_dir: Path, max_chars: int, max_files: int = 0) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in _read(input_path):
        groups[_source_key(row)].append(row)
    selected = sorted(groups)
    if max_files > 0:
        selected = selected[:max_files]
    reports = []
    for source in selected:
        source_dir = output_dir / _safe_name(source)
        report = _run_once(groups[source], "source", source_dir, max_chars)
        report["source_key"] = source
        report["promotable_to_batch"] = (
            report["independent_check"]["text_loss_groups"] == 0
            and report["independent_check"]["max_chars_respected"]
            and report["independent_check"]["ids_unique"]
            and report["quality_gate"]["rejected"] == 0
        )
        reports.append(report)
    summary = {
        "schema": 1,
        "input": str(input_path),
        "output_dir": str(output_dir),
        "max_chars": max_chars,
        "source_groups_total": len(groups),
        "source_groups_processed": len(reports),
        "source_groups_promotable": sum(report["promotable_to_batch"] for report in reports),
        "source_groups_review": sum(not report["promotable_to_batch"] for report in reports),
        "reports": reports,
        "status": "ok" if all(report["promotable_to_batch"] for report in reports) else "review",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "source-quality-report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-chars", type=int, default=2048)
    parser.add_argument("--max-files", type=int, default=0)
    args = parser.parse_args()
    summary = run(args.input, args.output_dir, args.max_chars, args.max_files)
    print(json.dumps({key: summary[key] for key in ("status", "source_groups_total", "source_groups_processed", "source_groups_promotable", "source_groups_review")}, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
