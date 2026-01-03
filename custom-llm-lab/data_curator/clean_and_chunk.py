#!/usr/bin/env python3
import json
import re
from pathlib import Path
from typing import Iterator, List, Optional

from transformers import AutoTokenizer

# ---------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------

INPUT_FILE = Path("extracted_text.jsonl")
OUTPUT_FILE = Path("train_chunks.jsonl")

TOKENIZER_NAME = "mistralai/Mistral-7B-v0.1"

CHUNK_SIZE = 1024
OVERLAP = 128
MIN_TOKENS = 50   # allow short but meaningful docs

# ---------------------------------------------------------------------
# TOKENIZER (tokenizer-only)
# ---------------------------------------------------------------------

tokenizer = AutoTokenizer.from_pretrained(
    TOKENIZER_NAME,
    use_fast=True,
)

print(f"Tokenizer: {TOKENIZER_NAME}")
print(f"Chunk size: {CHUNK_SIZE}")
print(f"Overlap: {OVERLAP}")
print("-" * 80)

# ---------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------

def load_jsonl(path: Path) -> Iterator[dict]:
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def extract_text(item: dict) -> Optional[str]:
    """
    Support multiple extractor formats
    """
    if "extracted_text" in item and isinstance(item["extracted_text"], str):
        return item["extracted_text"]
    if "text" in item and isinstance(item["text"], str):
        return item["text"]
    return None


def clean_text(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def chunk_tokens(tokens: List[int]) -> List[List[int]]:
    chunks = []
    start = 0
    n = len(tokens)

    while start < n:
        end = start + CHUNK_SIZE
        chunk = tokens[start:end]

        if len(chunk) < MIN_TOKENS:
            break

        chunks.append(chunk)
        start += CHUNK_SIZE - OVERLAP

    return chunks


# ---------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------

def main():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(INPUT_FILE)

    total_docs = 0
    written_chunks = 0

    with OUTPUT_FILE.open("w", encoding="utf-8") as out:
        for idx, item in enumerate(load_jsonl(INPUT_FILE)):
            raw_text = extract_text(item)
            if not raw_text:
                continue

            raw_text = raw_text.strip()
            if not raw_text:
                continue

            text = clean_text(raw_text)
            if not text:
                continue

            tokens = tokenizer.encode(text, add_special_tokens=False)

            if idx < 5:
                print(
                    f"[DEBUG] doc={idx} "
                    f"chars={len(text)} tokens={len(tokens)} "
                    f"name={item.get('name', 'N/A')}"
                )

            if len(tokens) < MIN_TOKENS:
                continue

            chunks = chunk_tokens(tokens)

            for chunk_ids in chunks:
                chunk_text = tokenizer.decode(
                    chunk_ids, skip_special_tokens=True
                )

                out.write(
                    json.dumps(
                        {
                            "text": chunk_text,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                written_chunks += 1

            total_docs += 1

    print("-" * 80)
    print(f"Documents processed: {total_docs}")
    print(f"Chunks written:      {written_chunks}")
    print(f"Output file:         {OUTPUT_FILE}")
    print("Done.")


if __name__ == "__main__":
    main()
