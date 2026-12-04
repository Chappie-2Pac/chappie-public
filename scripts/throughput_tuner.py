#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Simple throughput tuner for faster-whisper runs")
    parser.add_argument(
        "--summary",
        required=True,
        help="Path to pipeline_summary.json",
    )
    parser.add_argument(
        "--recommendation",
        help="Optional JSON file to write recommendations",
    )
    return parser.parse_args()


def _scan_input_bytes(summary: Dict[str, object]) -> Optional[int]:
    outputs = summary.get("outputs") or {}
    scan_path = outputs.get("scan_index")
    if not scan_path:
        return None
    total = 0
    try:
        with Path(scan_path).open("r", encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                size = entry.get("size")
                if isinstance(size, int):
                    total += size
    except Exception:
        return None
    return total


def _compute_duration(summary: Dict[str, object]) -> Optional[float]:
    stats = summary.get("stats", {})
    step_status = stats.get("step_status", {})
    transcribe = step_status.get("transcribe", {})
    duration = transcribe.get("duration_seconds")
    if isinstance(duration, (int, float)):
        return float(duration)
    return None


def main() -> None:
    args = parse_args()
    summary_path = Path(args.summary)
    if not summary_path.exists():
        raise SystemExit(f"Missing summary: {summary_path}")
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    duration = _compute_duration(payload)
    bytes_sum = _scan_input_bytes(payload)
    if duration is None or duration <= 0:
        raise SystemExit("Unable to determine transcribe duration from summary.")
    if bytes_sum is None:
        dataset_version = (payload.get("stats", {}).get("dataset_version") or {}).get("bytes")
        if isinstance(dataset_version, int):
            bytes_sum = dataset_version
    if not isinstance(bytes_sum, int):
        raise SystemExit("Unable to compute input byte size.")

    mb = bytes_sum / (1024**2)
    throughput = mb / duration

    recommendation = {
        "throughput_mb_per_s": round(throughput, 2),
        "duration_seconds": duration,
        "input_bytes": bytes_sum,
    }

    if throughput < 1.0:
        recommendation.update({"batch_size": 4, "max_chars": 400_000, "compute_type": "float16"})
    elif throughput < 2.0:
        recommendation.update({"batch_size": 3, "max_chars": 300_000, "compute_type": "float16"})
    else:
        recommendation.update({"batch_size": 2, "max_chars": 250_000, "compute_type": "float16"})

    print("Throughput tuner recommendations:")
    for key, value in recommendation.items():
        print(f"- {key}: {value}")

    if args.recommendation:
        target = Path(args.recommendation)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(recommendation, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Written recommendation JSON to {target}")


if __name__ == "__main__":
    main()
