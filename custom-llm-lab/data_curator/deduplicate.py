#!/usr/bin/env python3
import json
import hashlib
from pathlib import Path

SCAN_INDEX = "scan_index.jsonl"
DECISIONS_FILE = "llm_decisions.json"
OUTPUT_FILE = "dedup_index.json"


def sha256_file(path, chunk_size=1024 * 1024):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while chunk := f.read(chunk_size):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def main():
    decisions = json.load(open(DECISIONS_FILE, "r", encoding="utf-8"))
    hashes = {}
    dedup = {}

    print("Hashing ALLOW files...")
    for path, info in decisions.items():
        if info["decision"] != "ALLOW":
            continue

        p = Path(path)
        if not p.exists() or not p.is_file():
            continue

        h = sha256_file(p)
        if not h:
            continue

        if h not in hashes:
            hashes[h] = path
            dedup[path] = {
                "hash": h,
                "original": True,
            }
        else:
            dedup[path] = {
                "hash": h,
                "original": False,
                "duplicate_of": hashes[h],
            }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(dedup, f, indent=2, ensure_ascii=False)

    originals = sum(1 for v in dedup.values() if v["original"])
    dups = len(dedup) - originals

    print("Done.")
    print(f"Original files : {originals}")
    print(f"Duplicates     : {dups}")


if __name__ == "__main__":
    main()
