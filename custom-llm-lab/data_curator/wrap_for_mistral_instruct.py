#!/usr/bin/env python3
"""
wrap_for_mistral_instruct.py

Wandelt training_ready_units.jsonl in ein
Mistral-7B-Instruct-kompatibles Instruction-Dataset um.
"""

import json
from pathlib import Path

IN_PATH = Path("training_ready_units.jsonl")
OUT_PATH = Path("training_mistral_instruct.jsonl")

MAX_TOTAL_CHARS = 2048
INSTRUCTION_TEMPLATE = (
    "Explain the following technical concept clearly and concisely. "
    "Focus on practical understanding and real-world relevance."
)


def main():
    written = 0

    with IN_PATH.open("r", encoding="utf-8") as fin, \
         OUT_PATH.open("w", encoding="utf-8") as fout:

        for line in fin:
            obj = json.loads(line)

            text = obj.get("text", "").strip()
            if not text:
                continue

            instruction = INSTRUCTION_TEMPLATE

            # Reserve Platz für Instruction + Overhead
            overhead = len(instruction) + 200
            max_input_len = MAX_TOTAL_CHARS - overhead

            if len(text) > max_input_len:
                text = text[:max_input_len]

            record = {
                "instruction": instruction,
                "input": text,
                "output": ""  # self-supervised / continuation style
            }

            fout.write(json.dumps(record, ensure_ascii=False) + "\n")
            written += 1

    print("✔ Instruction wrapping completed")
    print(f"Written: {written}")
    print(f"File: {OUT_PATH.resolve()}")


if __name__ == "__main__":
    main()
