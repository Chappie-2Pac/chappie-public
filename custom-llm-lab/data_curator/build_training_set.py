#!/usr/bin/env python3
"""
build_training_set.py

Creates training candidates from classified_verified.jsonl
"""

import json
from pathlib import Path
from collections import Counter

# =========================
# CONFIG
# =========================

IN_FILE = Path("classified_verified.jsonl")
OUT_FILE = Path("train_candidates.jsonl")
DATASET_KEYWORDS_FILE = Path("dataset_keywords.json")

ALLOW_DECISION = "ALLOW"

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

def _normalize_keywords(raw) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.replace(";", ",").split(",")]
        return [p for p in parts if p]
    if isinstance(raw, list):
        items = []
        for item in raw:
            text = str(item or "").strip()
            if text:
                items.append(text)
        return items
    return []


def _load_dataset_keywords() -> list[str]:
    if not DATASET_KEYWORDS_FILE.exists():
        return []
    try:
        payload = json.loads(DATASET_KEYWORDS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(payload, dict):
        payload = payload.get("keywords") or payload.get("terms") or []
    return _normalize_keywords(payload)


def match_keywords(text: str, keywords: list[str]) -> tuple[bool, list[str]]:
    if not keywords:
        return True, []
    lowered = text.lower()
    hits = [kw for kw in keywords if kw.lower() in lowered]
    return bool(hits), hits

# =========================
# MAIN
# =========================

def main():
    total = 0
    allow = 0
    relevant = 0

    keyword_stats = Counter()
    dataset_keywords = _load_dataset_keywords()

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

            item_keywords = _normalize_keywords(item.get("keywords") or item.get("tags"))
            keywords = item_keywords or dataset_keywords
            matched, hits = match_keywords(text, keywords)
            if not matched:
                continue

            relevant += 1

            # collect stats
            for hit in hits:
                keyword_stats[hit] += 1

            item["training_candidate"] = True
            out.write(json.dumps(item, ensure_ascii=False) + "\n")

    print("-" * 80)
    print(f"Total files:            {total}")
    print(f"ALLOW files:            {allow}")
    print(f"Training candidates:    {relevant}")
    print(f"Retention from ALLOW:   {relevant / max(allow,1) * 100:.2f}%")
    print("-" * 80)
    if dataset_keywords:
        print(f"Dataset keywords:       {len(dataset_keywords)}")
    else:
        print("Dataset keywords:       none (accept all ALLOW)")
    if keyword_stats:
        print("Top matched keywords:")
        for k, v in keyword_stats.most_common(20):
            print(f"{k:30} {v}")

if __name__ == "__main__":
    main()
