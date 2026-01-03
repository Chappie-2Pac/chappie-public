#!/usr/bin/env python3
"""
build_training_set.py

Creates training candidates from classified_verified.jsonl
"""

import json
import re
from pathlib import Path
from collections import Counter

# =========================
# CONFIG
# =========================

IN_FILE = Path("classified_verified.jsonl")
OUT_FILE = Path("train_candidates.jsonl")

# strong = 1 hit is enough
STRONG_KEYWORDS = [
    r"\bllm\b",
    r"large language model",
    r"\bai\b",
    r"\bki\b",
    r"artificial intelligence",
    r"machine learning",
    r"deep learning",
    r"neural network",
    r"transformer",
    r"chatgpt",
    r"gpt[- ]?\d*",
]

# weak = need 2 hits
WEAK_KEYWORDS = [
    r"data analysis",
    r"datenanalyse",
    r"data science",
    r"\bpython\b",
    r"\brust\b",
    r"c\+\+",
    r"pandas",
    r"numpy",
    r"scikit[- ]?learn",
    r"tensorflow",
    r"pytorch",
    r"statistics",
    r"visualization",
    r"nlp",
]

ALLOW_DECISION = "ALLOW"

# =========================
# COMPILE REGEX
# =========================

STRONG_RE = [re.compile(k, re.I) for k in STRONG_KEYWORDS]
WEAK_RE = [re.compile(k, re.I) for k in WEAK_KEYWORDS]

# =========================
# HELPERS
# =========================

def text_of(item: dict) -> str:
    """Combine all available textual hints"""
    parts = [
        item.get("name", ""),
        item.get("path", ""),
    ]
    return " ".join(parts)

def is_relevant(text: str) -> bool:
    strong_hits = sum(bool(r.search(text)) for r in STRONG_RE)
    weak_hits = sum(bool(r.search(text)) for r in WEAK_RE)

    if strong_hits >= 1:
        return True
    if weak_hits >= 2:
        return True
    return False

# =========================
# MAIN
# =========================

def main():
    total = 0
    allow = 0
    relevant = 0

    keyword_stats = Counter()

    with IN_FILE.open("r", encoding="utf-8") as inp, \
         OUT_FILE.open("w", encoding="utf-8") as out:

        for line in inp:
            if not line.strip():
                continue

            item = json.loads(line)
            total += 1

            if item.get("decision") != ALLOW_DECISION:
                continue

            allow += 1
            text = text_of(item)

            if not is_relevant(text):
                continue

            relevant += 1

            # collect stats
            for r in STRONG_RE + WEAK_RE:
                if r.search(text):
                    keyword_stats[r.pattern] += 1

            item["training_candidate"] = True
            out.write(json.dumps(item, ensure_ascii=False) + "\n")

    print("-" * 80)
    print(f"Total files:            {total}")
    print(f"ALLOW files:            {allow}")
    print(f"Training candidates:    {relevant}")
    print(f"Retention from ALLOW:   {relevant / max(allow,1) * 100:.2f}%")
    print("-" * 80)
    print("Top matched keywords:")
    for k, v in keyword_stats.most_common(20):
        print(f"{k:30} {v}")

if __name__ == "__main__":
    main()
