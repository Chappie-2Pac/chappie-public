#!/usr/bin/env python3
"""
Summarize pipeline step throughput from an existing run.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Profile pipeline throughput from a run")
    parser.add_argument("--run-id", help="Pipeline run id (default: latest)")
    parser.add_argument(
        "--root",
        default="storage/pipelines",
        help="Pipeline root (default: storage/pipelines)",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    parser.add_argument(
        "--sort-by",
        choices=["step", "bytes", "duration", "throughput"],
        default="throughput",
        help="Sort output (default: throughput)",
    )
    parser.add_argument("--fast", action="store_true", help="Skip recursive dir sizing")
    return parser.parse_args()


def _parse_iso(value: str) -> Optional[float]:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def _read_json(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _read_jsonl(path: Path) -> List[dict]:
    items: List[dict] = []
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    items.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        return []
    return items


def _find_run(root: Path, run_id: Optional[str]) -> Path:
    if run_id:
        candidate = root / run_id
        if candidate.exists():
            return candidate
        raise FileNotFoundError(candidate)
    latest: Optional[Path] = None
    latest_mtime = 0.0
    for run_dir in root.iterdir():
        manifest = run_dir / "pipeline_manifest.json"
        if not manifest.exists():
            continue
        try:
            mtime = manifest.stat().st_mtime
        except OSError:
            continue
        if mtime >= latest_mtime:
            latest_mtime = mtime
            latest = run_dir
    if not latest:
        raise FileNotFoundError(f"No runs found in {root}")
    return latest


def _path_bytes(path: Path, *, fast: bool) -> int:
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    if not path.is_dir():
        return 0
    if fast:
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            try:
                total += child.stat().st_size
            except OSError:
                continue
    return total


def _duration_from_events(events: List[dict]) -> Dict[str, float]:
    starts: Dict[Tuple[str, int], float] = {}
    totals: Dict[str, float] = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        step = event.get("step")
        if not step:
            continue
        name = str(step)
        if event.get("event") == "step_start":
            ts = _parse_iso(str(event.get("timestamp") or ""))
            if ts:
                key = (name, int(event.get("step_index") or 0))
                starts[key] = ts
        if event.get("event") in {"step_end", "step_skip"}:
            duration = event.get("duration_seconds")
            if isinstance(duration, (int, float)):
                totals[name] = totals.get(name, 0.0) + float(duration)
                continue
            ts = _parse_iso(str(event.get("timestamp") or ""))
            key = (name, int(event.get("step_index") or 0))
            start = starts.get(key)
            if ts and start:
                totals[name] = totals.get(name, 0.0) + max(0.0, ts - start)
    return totals


def _step_output_paths(workspace: Path, outputs: Dict[str, str]) -> Dict[str, List[Path]]:
    mapping: Dict[str, List[Path]] = {
        "search": [workspace / "search_results.json"],
        "download": [workspace / "download_manifest.json"],
        "scan": [workspace / "scan_index.jsonl"],
        "manifest": [workspace / "dataset_manifest.json"],
        "classify": [workspace / "classified.jsonl"],
        "verify": [workspace / "classified_verified.jsonl"],
        "build": [workspace / "train_candidates.jsonl"],
        "extract": [workspace / "extracted_text.jsonl", workspace / "extracted_text"],
        "chunk": [workspace / "train_chunks.jsonl", workspace / "train_chunks"],
        "dedup": [workspace / "train_chunks_dedup.jsonl", workspace / "train_chunks_dedup"],
        "teach": [workspace / "teaching_units.jsonl"],
        "init_db": [workspace / "data_curator.db"],
        "ingest_units": [workspace / "ingest_units.done"],
        "export_ready": [workspace / "training_ready_units.jsonl"],
        "quality": [workspace / "quality_filtered.jsonl", workspace / "quality_report.json"],
        "evaluate": [workspace / "eval_report.json"],
        "wrap": [workspace / "training_mistral_instruct.jsonl"],
        "train": [workspace / "trained_model"],
        "transcribe": [workspace / "transcribed_text.jsonl", workspace / "transcribed_text"],
    }
    for key, value in outputs.items():
        if not value:
            continue
        path = Path(value)
        if not path.is_absolute():
            path = workspace / path
        if key == "transcribed_text":
            mapping["transcribe"].insert(0, path)
        elif key == "extracted_text":
            mapping["extract"].insert(0, path)
        elif key == "train_chunks":
            mapping["chunk"].insert(0, path)
        elif key == "train_chunks_dedup":
            mapping["dedup"].insert(0, path)
        elif key == "training_ready_units":
            mapping["export_ready"].insert(0, path)
        elif key == "quality_filtered":
            mapping["quality"].insert(0, path)
        elif key == "quality_report":
            mapping["quality"].insert(0, path)
        elif key == "training_mistral_instruct":
            mapping["wrap"].insert(0, path)
        elif key == "trained_model":
            mapping["train"].insert(0, path)
    return mapping


def main() -> int:
    args = parse_args()
    root = Path(args.root).expanduser()
    run_dir = _find_run(root, args.run_id)
    manifest = _read_json(run_dir / "pipeline_manifest.json") or {}
    summary = _read_json(run_dir / "pipeline_summary.json") or {}
    outputs = dict(manifest.get("outputs") or {})
    outputs.update(summary.get("outputs") or {})

    durations = dict((summary.get("stats") or {}).get("step_durations") or {})
    if not durations:
        events = _read_jsonl(run_dir / "pipeline_events.jsonl")
        durations = _duration_from_events(events)

    step_paths = _step_output_paths(run_dir, outputs)
    rows = []
    for step, paths in step_paths.items():
        unique: List[Path] = []
        for path in paths:
            if path in unique:
                continue
            if path.exists():
                unique.append(path)
        if not unique:
            continue
        total_bytes = sum(_path_bytes(path, fast=args.fast) for path in unique)
        duration = float(durations.get(step, 0.0))
        throughput = total_bytes / duration if duration > 0 else 0.0
        rows.append(
            {
                "step": step,
                "bytes": total_bytes,
                "duration_seconds": duration,
                "throughput_bps": throughput,
            }
        )

    sort_key = args.sort_by
    if sort_key == "bytes":
        rows.sort(key=lambda item: item["bytes"], reverse=True)
    elif sort_key == "duration":
        rows.sort(key=lambda item: item["duration_seconds"], reverse=True)
    elif sort_key == "throughput":
        rows.sort(key=lambda item: item["throughput_bps"], reverse=True)
    else:
        rows.sort(key=lambda item: item["step"])

    if args.json:
        payload = {
            "run_id": manifest.get("run_id") or run_dir.name,
            "workspace": str(run_dir),
            "rows": rows,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"Run: {manifest.get('run_id') or run_dir.name}")
    print(f"Workspace: {run_dir}")
    print("step | bytes | seconds | MB/s")
    for row in rows:
        mb_per_s = (row["throughput_bps"] / (1024 * 1024)) if row["throughput_bps"] else 0.0
        print(
            f"{row['step']:<10} {row['bytes']:>12} {row['duration_seconds']:>9.2f} {mb_per_s:>8.2f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
