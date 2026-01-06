#!/usr/bin/env python3
from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import List


def _split_languages(value: str) -> List[str]:
    langs: List[str] = []
    for item in value.split(","):
        item = item.strip().lower()
        if item:
            langs.append(item)
    return langs


def _count_lines(path: Path) -> int:
    if not path.exists():
        return 0
    count = 0
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.strip():
                count += 1
    return count


def _format_eta(seconds: float | None) -> str:
    if seconds is None or seconds <= 0:
        return "n/a"
    remaining = int(seconds)
    minutes, sec = divmod(remaining, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h{minutes:02d}m{sec:02d}s"
    if minutes:
        return f"{minutes}m{sec:02d}s"
    return f"{sec}s"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Monitor refine_teaching_units progress")
    parser.add_argument("--input", required=True, help="Input teaching_units.jsonl")
    parser.add_argument("--output", required=True, help="Output teaching_units_refined.jsonl")
    parser.add_argument("--languages", default="de,en", help="Comma-separated languages")
    parser.add_argument("--interval", type=int, default=30, help="Polling interval in seconds")
    parser.add_argument("--once", action="store_true", help="Print once and exit")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)
    if not input_path.exists():
        raise SystemExit(f"Missing input: {input_path}")

    languages = _split_languages(args.languages)
    if not languages:
        raise SystemExit("No languages specified.")

    total_units = _count_lines(input_path) * len(languages)
    start_done = _count_lines(output_path)
    start_time = time.time()

    while True:
        now = time.time()
        done = _count_lines(output_path)
        done = min(done, total_units) if total_units else done
        elapsed = max(now - start_time, 1e-6)
        delta_done = max(done - start_done, 0)
        rate_per_sec = delta_done / elapsed if elapsed else 0.0
        rate_per_min = rate_per_sec * 60.0
        remaining = max(total_units - done, 0) if total_units else 0
        eta = (remaining / rate_per_sec) if rate_per_sec > 0 else None
        percent = (done / total_units * 100.0) if total_units else 0.0
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")

        print(
            f"[{timestamp}] {done}/{total_units} ({percent:.1f}%) "
            f"rate {rate_per_min:.2f} lines/min eta {_format_eta(eta)}"
        )

        if args.once:
            break
        time.sleep(max(args.interval, 1))


if __name__ == "__main__":
    main()
