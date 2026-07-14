# pack_and_split.py
import json
import random
from pathlib import Path

INPUT = Path("filtered_final.jsonl")
TRAIN = Path("final_train.jsonl")
VAL = Path("final_val.jsonl")

VAL_RATIO = 0.05
random.seed(42)

def main():
    items = [json.loads(l) for l in INPUT.open("r", encoding="utf-8")]
    random.shuffle(items)

    split = int(len(items) * (1 - VAL_RATIO))
    train, val = items[:split], items[split:]

    with TRAIN.open("w", encoding="utf-8") as f:
        for x in train:
            f.write(json.dumps({"text": x["text"]}, ensure_ascii=False) + "\n")

    with VAL.open("w", encoding="utf-8") as f:
        for x in val:
            f.write(json.dumps({"text": x["text"]}, ensure_ascii=False) + "\n")

    print(f"Train: {len(train)}  Val: {len(val)}")

if __name__ == "__main__":
    main()
