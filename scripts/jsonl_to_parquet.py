#!/usr/bin/env python3
"""
Convert JSONL files to Parquet (optional, requires pyarrow).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert JSONL to Parquet")
    parser.add_argument("--input", required=True, help="Input JSONL file or directory")
    parser.add_argument("--output", required=True, help="Output Parquet file or directory")
    return parser.parse_args()


def _iter_inputs(path: Path) -> Iterable[Path]:
    if path.is_dir():
        return sorted(path.glob("*.jsonl"))
    return [path]


def main() -> int:
    try:
        import pyarrow.json as paj
        import pyarrow.parquet as pq
    except Exception as exc:
        print(f"[Parquet] pyarrow not available: {exc}")
        return 2

    args = parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)
    if not input_path.exists():
        raise FileNotFoundError(input_path)

    if input_path.is_dir():
        output_path.mkdir(parents=True, exist_ok=True)
        for src in _iter_inputs(input_path):
            target = output_path / f"{src.stem}.parquet"
            table = paj.read_json(src)
            pq.write_table(table, target)
            print(f"[Parquet] wrote {target}")
        return 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    table = paj.read_json(input_path)
    pq.write_table(table, output_path)
    print(f"[Parquet] wrote {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
