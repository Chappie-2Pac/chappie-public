# quality_filter.py
import json
import re
from pathlib import Path

INPUT = Path("train_chunks.jsonl")
OUTPUT = Path("filtered_quality.jsonl")

MIN_CHARS = 200
MAX_CHARS = 6000
MAX_SYMBOL_RATIO = 0.35
MAX_REPEAT_LINE_RATIO = 0.25

def is_good(text: str) -> bool:
    if len(text) < MIN_CHARS or len(text) > MAX_CHARS:
        return False

    symbol_ratio = sum(not c.isalnum() and not c.isspace() for c in text) / len(text)
    if symbol_ratio > MAX_SYMBOL_RATIO:
        return False

    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines:
        return False

    unique_ratio = len(set(lines)) / len(lines)
    if unique_ratio < (1 - MAX_REPEAT_LINE_RATIO):
        return False

    if re.search(r"(cookie|privacy|terms|all rights reserved)", text, re.I):
        return False

    return True

def main():
    kept = 0
    with INPUT.open("r", encoding="utf-8") as fin, OUTPUT.open("w", encoding="utf-8") as fout:
        for line in fin:
            item = json.loads(line)
            if is_good(item["text"]):
                fout.write(json.dumps(item, ensure_ascii=False) + "\n")
                kept += 1

    print(f"Quality filter kept: {kept}")

if __name__ == "__main__":
    main()
