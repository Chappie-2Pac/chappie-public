#!/usr/bin/env python3
"""Run deterministic local quality loops without changing the input JSONL."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CURATOR = ROOT / "custom-llm-lab" / "data_curator"
sys.path.insert(0, str(CURATOR))
from repair_training_units import process as repair_process  # noqa: E402
from validate_teaching_units import validate  # noqa: E402


def _read(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            if raw.strip():
                try:
                    item = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    rows.append(item)
    return rows


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _normal(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _text(row: dict[str, Any]) -> str:
    for key in ("text", "input", "output", "content"):
        if isinstance(row.get(key), str) and row[key].strip():
            return row[key]
    return ""


def _independent_check(before: list[dict[str, Any]], after: list[dict[str, Any]], max_chars: int) -> dict[str, Any]:
    before_groups = {str(row.get("id", index)): _normal(_text(row)) for index, row in enumerate(before)}
    after_groups: dict[str, list[str]] = {}
    for index, row in enumerate(after):
        key = str(row.get("segment_of") or row.get("id") or index)
        after_groups.setdefault(key, []).append(_normal(_text(row)))
    missing = []
    for key, original in before_groups.items():
        rebuilt = _normal(" ".join(after_groups.get(key, [])))
        if original and rebuilt != original:
            missing.append(key)
    lengths = [len(_text(row)) for row in after if _text(row)]
    return {
        "input_records": len(before),
        "repaired_records": len(after),
        "text_loss_groups": len(missing),
        "text_loss_examples": missing[:20],
        "max_text_length": max(lengths, default=0),
        "max_chars_respected": all(length <= max_chars for length in lengths),
        "ids_unique": len({str(row.get("id")) for row in after}) == len(after),
    }


def _run_gate(input_path: Path, output_path: Path, report_path: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "quality_gate.py"),
            "--input", str(input_path),
            "--output", str(output_path),
            "--report", str(report_path),
            "--min-chars", "1",
        ],
        check=True,
        cwd=ROOT,
    )


def _run_once(rows: list[dict[str, Any]], label: str, output_dir: Path, max_chars: int) -> dict[str, Any]:
    input_path = output_dir / f"{label}.input.jsonl"
    repaired_path = output_dir / f"{label}.repaired.jsonl"
    repair_report_path = output_dir / f"{label}.repair-report.json"
    gate_path = output_dir / f"{label}.gate.jsonl"
    gate_report_path = output_dir / f"{label}.gate-report.json"
    validation_report_path = output_dir / f"{label}.validation-report.json"
    _write(input_path, rows)
    repair_report = repair_process(input_path, repaired_path, repair_report_path, max_chars)
    repaired = _read(repaired_path)
    _run_gate(repaired_path, gate_path, gate_report_path)
    gate_report = json.loads(gate_report_path.read_text(encoding="utf-8"))
    validation_report = validate(repaired_path)
    validation_report_path.write_text(json.dumps(validation_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    independent = _independent_check(rows, repaired, max_chars)
    return {
        "label": label,
        "analysis": {"input_records": len(rows), "input_text_records": sum(bool(_text(row)) for row in rows)},
        "repair": repair_report["counts"],
        "validation": validation_report["counts"],
        "quality_gate": {
            "accepted": gate_report.get("accepted", 0),
            "review": gate_report.get("review", 0),
            "rejected": gate_report.get("rejected", 0),
            "flags": gate_report.get("review_flag_counts", {}),
        },
        "independent_check": independent,
        "ab": {
            "records_delta": len(repaired) - len(rows),
            "text_loss_groups": independent["text_loss_groups"],
            "max_chars_respected": independent["max_chars_respected"],
        },
    }


def run(input_path: Path, output_dir: Path, max_chars: int) -> dict[str, Any]:
    rows = _read(input_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    reports: list[dict[str, Any]] = []
    for batch in range(10):
        reports.append(_run_once(rows[batch * 10 : (batch + 1) * 10], f"small-{batch + 1:02d}", output_dir, max_chars))
    reports.append(_run_once(rows[:100], "medium-100", output_dir, max_chars))
    reports.append(_run_once(rows, "full", output_dir, max_chars))
    summary = {
        "schema": 1,
        "input": str(input_path),
        "output_dir": str(output_dir),
        "max_chars": max_chars,
        "loops": reports,
        "status": "ok" if all(item["independent_check"]["text_loss_groups"] == 0 for item in reports) else "review",
    }
    (output_dir / "quality-loops-report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-chars", type=int, default=2048)
    args = parser.parse_args()
    summary = run(args.input, args.output_dir, args.max_chars)
    print(json.dumps({"status": summary["status"], "loops": len(summary["loops"])}, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
