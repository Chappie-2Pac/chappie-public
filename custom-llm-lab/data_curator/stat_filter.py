# stat_filter.py
import json
import math
import re
from pathlib import Path

INPUT = Path("filtered_quality.jsonl")
OUTPUT = Path("filtered_final.jsonl")

MIN_TTR = 0.25
MIN_ENTROPY = 3.5
MAX_REPEAT_RATIO = 0.20

def entropy(text: str) -> float:
    freq = {}
    for c in text:
        freq[c] = freq.get(c, 0) + 1
    total = len(text)
    return -sum((n/total) * math.log2(n/total) for n in freq.values())

def ttr(text: str) -> float:
    words = re.findall(r"\w+", text.lower())
    return len(set(words)) / max(len(words), 1)

def repeat_ratio(text: str) -> float:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return 1 - (len(set(lines)) / max(len(lines), 1))

def is_good(text: str) -> bool:
    if ttr(text) < MIN_TTR:
        return False
    if entropy(text) < MIN_ENTROPY:
        return False
    if repeat_ratio(text) > MAX_REPEAT_RATIO:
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

    print(f"Stat filter kept: {kept}")

if __name__ == "__main__":
    main()
