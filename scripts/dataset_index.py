#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


INDEX_PATH = Path("storage") / "dataset_versions.jsonl"


def _load_index(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.exists():
        return []
    entries: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            entries.append(payload)
    return entries


def _filter_by(entries: Iterable[Dict[str, Any]], **filters: Optional[str]) -> List[Dict[str, Any]]:
    result = []
    for entry in entries:
        match = True
        for key, expected in filters.items():
            if not expected:
                continue
            if str(entry.get(key) or "").lower() != expected.lower():
                match = False
                break
        if match:
            result.append(entry)
    return result


def _format_entry(entry: Dict[str, Any]) -> str:
    return (
        f"run={entry.get('run_id')} lineage={entry.get('lineage_id')} "
        f"bytes={entry.get('dataset_bytes')} records={entry.get('dataset_records')} "
        f"sha256={entry.get('dataset_sha256')} path={entry.get('dataset_path')}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect storage/dataset_versions.jsonl")
    parser.add_argument("--latest", type=int, default=5, help="Show the latest N entries (default: 5)")
    parser.add_argument("--run-id", help="Filter by run_id")
    parser.add_argument("--lineage-id", help="Filter by lineage_id")
    args = parser.parse_args()

    entries = list(_load_index(INDEX_PATH))
    if args.run_id or args.lineage_id:
        entries = _filter_by(entries, run_id=args.run_id, lineage_id=args.lineage_id)
    entries = entries[-args.latest :] if args.latest > 0 else entries

    if not entries:
        print("[DatasetIndex] No entries found.")
        return 0

    for entry in entries:
        print(_format_entry(entry))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
