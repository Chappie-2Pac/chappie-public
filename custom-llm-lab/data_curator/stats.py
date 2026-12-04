#!/usr/bin/env python3
import json
from collections import Counter

DECISIONS_FILE = "llm_decisions.json"
DEDUP_FILE = "dedup_index.json"


def main():
    decisions = json.load(open(DECISIONS_FILE, "r", encoding="utf-8"))
    counter = Counter(d["decision"] for d in decisions.values())

    print("=== Classification Stats ===")
    for k, v in counter.items():
        print(f"{k:7}: {v}")

    if not decisions:
        return

    try:
        dedup = json.load(open(DEDUP_FILE, "r", encoding="utf-8"))
        originals = sum(1 for v in dedup.values() if v["original"])
        dups = len(dedup) - originals

        print("\n=== Deduplication ===")
        print(f"Unique files   : {originals}")
        print(f"Duplicates     : {dups}")
    except FileNotFoundError:
        print("\n(no dedup_index.json yet)")


if __name__ == "__main__":
    main()
