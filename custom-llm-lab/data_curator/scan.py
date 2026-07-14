#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
from typing import Iterable, Set

# ---------------- CONFIG ----------------

DEFAULT_ROOT = Path(
    os.environ.get("CHAPPIE_SCAN_ROOT") or (Path("storage") / "inbox")
)
DEFAULT_OUTPUT = os.environ.get("CHAPPIE_SCAN_OUTPUT") or "scan_index.jsonl"

SKIP_DIR_NAMES = {
    ".git",
    ".cache",
    "__pycache__",
    ".venv",
    "node_modules",
}

# ----------------------------------------


def should_skip_dir(path: Path, skip_names: Set[str]) -> bool:
    return path.name.lower() in skip_names


def scan(root: Path, skip_names: Set[str]) -> Iterable[dict]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirpath = Path(dirpath)

        dirnames[:] = [
            d for d in dirnames
            if not should_skip_dir(dirpath / d, skip_names)
        ]

        for name in filenames:
            full_path = dirpath / name
            try:
                stat = full_path.stat()
                size = stat.st_size
            except Exception:
                size = 0

            yield {
                "path": str(full_path),
                "name": name,
                "extension": full_path.suffix.lower().lstrip("."),
                "size": size,
            }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scan files into scan_index.jsonl")
    parser.add_argument(
        "--root",
        default=str(DEFAULT_ROOT),
        help="Root directory to scan (default: CHAPPIE_SCAN_ROOT or storage/inbox)",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT),
        help="Output JSONL path (default: CHAPPIE_SCAN_OUTPUT or scan_index.jsonl)",
    )
    parser.add_argument(
        "--skip-dir",
        action="append",
        default=[],
        help="Additional directory names to skip (repeatable)",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    root_dir = Path(args.root).expanduser()
    output_file = Path(args.output).expanduser()
    if not root_dir.exists():
        raise SystemExit(f"Scan root does not exist: {root_dir}")

    skip_names = {name.lower() for name in SKIP_DIR_NAMES}
    skip_names.update({str(name).lower() for name in args.skip_dir if str(name).strip()})

    print(f"Scanning: {root_dir}")
    print(f"Output:   {output_file}")
    print("-" * 60)

    count = 0
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with output_file.open("w", encoding="utf-8") as f:
        for entry in scan(root_dir, skip_names):
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            count += 1
            if count % 1000 == 0:
                print(f"Scanned {count} files...")

    print(f"\nDone. Total files indexed: {count}")


if __name__ == "__main__":
    main()
