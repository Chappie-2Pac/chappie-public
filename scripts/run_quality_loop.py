#!/usr/bin/env python3
"""Run repeatable small or large local data-quality loops.

The loop writes all generated artifacts below ``--output-dir`` and never modifies
the input dataset. It deliberately orchestrates deterministic repair and review
steps only; it does not call models, networks, training, deployment, or publish
commands.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CURATOR = ROOT / "custom-llm-lab" / "data_curator"
sys.path.insert(0, str(CURATOR))
from repair_source_chunks import repair as repair_sources  # noqa: E402
from repair_training_units import process as repair_units  # noqa: E402


def load_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def row_hashes(path: Path) -> list[str]:
    return [
        hashlib.sha256(json.dumps(row, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        for row in load_rows(path)
    ]


def evaluate(rows: list[dict[str, Any]], min_chars: int, max_chars: int) -> dict[str, Any]:
    valid = [row for row in rows if isinstance(row.get("text"), str) and row["text"].strip()]
    lengths = [len(row["text"].strip()) for row in valid]
    normalized = [" ".join(row["text"].lower().split()) for row in valid]
    seen: set[str] = set()
    duplicates = 0
    for text in normalized:
        digest = hashlib.sha1(text.encode()).hexdigest()
        if digest in seen:
            duplicates += 1
        seen.add(digest)
    return {
        "records": len(rows),
        "valid_text": len(valid),
        "empty_or_invalid": len(rows) - len(valid),
        "short": sum(length < min_chars for length in lengths),
        "long": sum(length > max_chars for length in lengths),
        "duplicates": duplicates,
        "unique_ids": len({str(row.get("id")) for row in rows if row.get("id") is not None}),
        "min_length": min(lengths) if lengths else 0,
        "max_length": max(lengths) if lengths else 0,
    }


def run_quality_gate(input_path: Path, output_path: Path, report_path: Path, min_chars: int, max_chars: int) -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "quality_gate.py"),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--report",
            str(report_path),
            "--min-chars",
            str(min_chars),
            "--max-chars",
            str(max_chars),
        ],
        check=True,
    )


def run_loop(args: argparse.Namespace) -> dict[str, Any]:
    source_rows = load_rows(args.input)
    rng = random.Random(args.seed)
    if args.mode == "small":
        sample_size = min(args.sample_size, len(source_rows))
        selected = rng.sample(source_rows, sample_size)
    else:
        selected = source_rows

    args.output_dir.mkdir(parents=True, exist_ok=True)
    selected_path = args.output_dir / "selected.jsonl"
    write_rows(selected_path, selected)
    iterations: list[dict[str, Any]] = []
    current = selected_path

    for iteration in range(1, args.iterations + 1):
        unit_path = args.output_dir / f"iteration-{iteration:02d}.units-repaired.jsonl"
        unit_report = args.output_dir / f"iteration-{iteration:02d}.units-repair.json"
        source_path = args.output_dir / f"iteration-{iteration:02d}.source-repaired.jsonl"
        source_report = args.output_dir / f"iteration-{iteration:02d}.source-repair.json"
        gate_path = args.output_dir / f"iteration-{iteration:02d}.quality-filtered.jsonl"
        gate_report = args.output_dir / f"iteration-{iteration:02d}.quality.json"
        stable_path = args.output_dir / f"iteration-{iteration:02d}.stable.jsonl"
        stable_report = args.output_dir / f"iteration-{iteration:02d}.stable.json"

        repair_units(current, unit_path, unit_report, args.max_chars)
        repair_sources(unit_path, source_path, source_report, args.source_root, args.source_chars, args.overlap_chars)
        run_quality_gate(source_path, gate_path, gate_report, args.min_chars, args.max_chars)
        repair_sources(source_path, stable_path, stable_report, args.source_root, args.source_chars, args.overlap_chars)

        first_hashes = row_hashes(source_path)
        stable_hashes = row_hashes(stable_path)
        rows = load_rows(source_path)
        iterations.append(
            {
                "iteration": iteration,
                "input_records": len(load_rows(current)),
                "source_repaired_records": len(rows),
                "evaluation": evaluate(rows, args.min_chars, args.max_chars),
                "quality_gate": json.loads(gate_report.read_text(encoding="utf-8")),
                "idempotent": first_hashes == stable_hashes,
            }
        )
        current = stable_path

    report = {
        "mode": args.mode,
        "seed": args.seed,
        "iterations": args.iterations,
        "input": str(args.input),
        "output_dir": str(args.output_dir),
        "results": iterations,
    }
    report_path = args.output_dir / "loop-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--mode", choices=["small", "large"], required=True)
    parser.add_argument("--sample-size", type=int, default=100)
    parser.add_argument("--iterations", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20261101)
    parser.add_argument("--max-chars", type=int, default=2048)
    parser.add_argument("--source-chars", type=int, default=1200)
    parser.add_argument("--overlap-chars", type=int, default=200)
    parser.add_argument("--min-chars", type=int, default=200)
    args = parser.parse_args()
    if args.sample_size < 1 or args.iterations < 1:
        parser.error("sample-size and iterations must be positive")
    report = run_loop(args)
    print(json.dumps({"mode": report["mode"], "iterations": len(report["results"]), "output_dir": report["output_dir"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
