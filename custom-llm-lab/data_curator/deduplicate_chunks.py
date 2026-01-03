#!/usr/bin/env python3
"""
deduplicate_chunks.py
- Exact + Near deduplication
- Input:  train_chunks.jsonl
- Output: train_chunks_dedup.jsonl
"""

import json
import hashlib
from pathlib import Path

# =========================
# CONFIG
# =========================

INPUT_FILE = Path("train_chunks.jsonl")
OUTPUT_FILE = Path("train_chunks_dedup.jsonl")

MIN_CHARS = 200
SHINGLE_SIZE = 5
JACCARD_THRESHOLD = 0.9

# =========================
# HELPERS
# =========================

def load_jsonl(path: Path):
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)

def normalize(text: str) -> str:
    return " ".join(text.lower().split())

def sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()

def shingles(text: str):
    words = text.split()
    for i in range(len(words) - SHINGLE_SIZE + 1):
        yield " ".join(words[i:i + SHINGLE_SIZE])

def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)

# =========================
# MAIN
# =========================

def main():
    seen_hashes = set()
    shingle_sets = []

    kept = 0
    dropped_exact = 0
    dropped_near = 0

    with OUTPUT_FILE.open("w", encoding="utf-8") as out:
        for item in load_jsonl(INPUT_FILE):
            text = item.get("text", "").strip()
            if len(text) < MIN_CHARS:
                continue

            norm = normalize(text)

            # --- Exact dedup
            h = sha1(norm)
            if h in seen_hashes:
                dropped_exact += 1
                continue
            seen_hashes.add(h)

            # --- Near dedup
            sh = set(shingles(norm))
            duplicate = False
            for prev in shingle_sets:
                if jaccard(sh, prev) >= JACCARD_THRESHOLD:
                    dropped_near += 1
                    duplicate = True
                    break

            if duplicate:
                continue

            shingle_sets.append(sh)
            out.write(json.dumps({"text": text}, ensure_ascii=False) + "\n")
            kept += 1

    print("-" * 80)
    print(f"Kept chunks:        {kept}")
    print(f"Dropped exact:      {dropped_exact}")
    print(f"Dropped near:       {dropped_near}")
    print(f"Output file:        {OUTPUT_FILE}")
    print("Done.")

if __name__ == "__main__":
    main()
