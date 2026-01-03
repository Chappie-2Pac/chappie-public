#!/usr/bin/env python3
import json
import os
from pathlib import Path

# ---------------- CONFIG ----------------

ROOT_DIR = Path.home() / "Downloads"
OUTPUT_FILE = "scan_index.jsonl"

SKIP_DIR_NAMES = {
    ".git",
    ".cache",
    "__pycache__",
    ".venv",
    "node_modules",
}

# ----------------------------------------


def should_skip_dir(path: Path) -> bool:
    return path.name.lower() in SKIP_DIR_NAMES


def scan(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirpath = Path(dirpath)

        dirnames[:] = [
            d for d in dirnames
            if not should_skip_dir(dirpath / d)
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


def main():
    print(f"Scanning: {ROOT_DIR}")
    print(f"Output:   {OUTPUT_FILE}")
    print("-" * 60)

    count = 0
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for entry in scan(ROOT_DIR):
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            count += 1
            if count % 1000 == 0:
                print(f"Scanned {count} files...")

    print(f"\nDone. Total files indexed: {count}")


if __name__ == "__main__":
    main()
