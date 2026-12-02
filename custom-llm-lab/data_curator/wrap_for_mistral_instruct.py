#!/usr/bin/env python3
"""
wrap_for_mistral_instruct.py

Wandelt training_ready_units.jsonl in ein
Mistral-7B-Instruct-kompatibles Instruction-Dataset um.
"""

import json
import argparse
from pathlib import Path

from repair_training_units import split_readable

IN_PATH = Path("training_ready_units.jsonl")
OUT_PATH = Path("training_mistral_instruct.jsonl")

MAX_TOTAL_CHARS = 2048
INSTRUCTION_TEMPLATE = (
    "Explain the following technical concept clearly and concisely. "
    "Focus on practical understanding and real-world relevance."
)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=IN_PATH)
    parser.add_argument("--output", type=Path, default=OUT_PATH)
    parser.add_argument(
        "--include-review",
        action="store_true",
        help=(
            "Deprecated compatibility flag; review/non-accepted records are "
            "always blocked and are never wrapped for training."
        ),
    )
    return parser.parse_args()


def main():
    args = parse_args()
    written = 0
    skipped_review = 0
    skipped_rejected = 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.input.open("r", encoding="utf-8") as fin, \
         args.output.open("w", encoding="utf-8") as fout:

        for line in fin:
            obj = json.loads(line)

            if obj.get("quality_status") == "review":
                skipped_review += 1
                continue
            if obj.get("quality_status") not in (None, "accepted"):
                skipped_rejected += 1
                continue
            if obj.get("provenance_status") == "review":
                skipped_rejected += 1
                continue
            if obj.get("decision") in {"drop", "reject", "rejected"}:
                skipped_rejected += 1
                continue

            text = obj.get("text", "").strip()
            if not text:
                continue

            instruction = INSTRUCTION_TEMPLATE

            # Reserve Platz für Instruction + Overhead
            overhead = len(instruction) + 200
            max_input_len = MAX_TOTAL_CHARS - overhead

            parts = split_readable(text, max_input_len)
            for index, part in enumerate(parts, start=1):
                record = {
                    "id": str(obj.get("id", f"row-{written + 1}"))
                    if len(parts) == 1
                    else f"{obj.get('id', 'unit')}::segment-{index:03d}",
                    "instruction": instruction,
                    "input": part,
                    "output": "",  # self-supervised / continuation style
                    "training_mode": "self_supervised_continuation",
                }
                for key in (
                    "type",
                    "topic",
                    "source",
                    "source_path",
                    "source_file",
                    "source_sha256",
                    "extraction_method",
                    "quality_status",
                    "quality_flags",
                    "provenance_status",
                    "provenance_flags",
                ):
                    if key in obj:
                        record[key] = obj[key]
                if len(parts) > 1:
                    record.update({
                        "segment_of": str(obj.get("id", "unit")),
                        "segment_index": index,
                        "segment_count": len(parts),
                        "repair_status": "segmented_without_loss",
                    })
                fout.write(json.dumps(record, ensure_ascii=False) + "\n")
                written += 1

    print("✔ Instruction wrapping completed")
    print(f"Written: {written}")
    print(f"Skipped review: {skipped_review}")
    print(f"Skipped rejected/non-accepted: {skipped_rejected}")
    print(f"File: {args.output.resolve()}")


if __name__ == "__main__":
    main()
