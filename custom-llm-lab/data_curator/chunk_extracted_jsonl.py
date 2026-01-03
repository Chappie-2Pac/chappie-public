#!/usr/bin/env python3
"""
chunk_extracted_jsonl.py

Phase 1B – Chunking direkt aus extracted_text.jsonl
Deterministisch, kein LLM
"""

import duckdb
import json
import uuid
from pathlib import Path
from datetime import datetime, UTC

DB_PATH = Path("data_curator.db")
INPUT_JSONL = Path("extracted_text.jsonl")

MIN_CHARS = 400
MAX_CHARS = 900
OVERLAP_CHARS = 120


def chunk_text(text: str):
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks = []
    current = ""

    for p in paragraphs:
        if len(current) + len(p) <= MAX_CHARS:
            current += ("\n\n" + p) if current else p
        else:
            if len(current) >= MIN_CHARS:
                chunks.append(current)
                current = p
            else:
                current += "\n\n" + p

    if current and len(current) >= MIN_CHARS:
        chunks.append(current)

    final = []
    for i, c in enumerate(chunks):
        if i > 0:
            overlap = chunks[i - 1][-OVERLAP_CHARS:]
            c = overlap + "\n\n" + c
        final.append(c)

    return final


def main():
    con = duckdb.connect(str(DB_PATH))

    inserted = 0
    skipped = 0

    with INPUT_JSONL.open("r", encoding="utf-8") as f:
        for line in f:
            obj = json.loads(line)
            text = obj.get("text", "").strip()
            path = obj.get("path")
            name = obj.get("name")

            if len(text) < MIN_CHARS:
                skipped += 1
                continue

            # file_id lookup
            res = con.execute(
                "SELECT file_id FROM files WHERE path = ?",
                [path]
            ).fetchone()

            if not res:
                skipped += 1
                continue

            file_id = res[0]
            chunks = chunk_text(text)

            for idx, chunk in enumerate(chunks):
                con.execute(
                    """
                    INSERT INTO teaching_units (
                        unit_id,
                        source_file,
                        unit_type,
                        topic,
                        content,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [
                        str(uuid.uuid4()),
                        str(file_id),
                        "raw_chunk",
                        name,
                        json.dumps({
                            "text": chunk,
                            "chunk_index": idx,
                            "source": path
                        }),
                        datetime.now(UTC),
                    ]
                )
                inserted += 1

            if inserted and inserted % 1000 == 0:
                print(f"[+] Inserted {inserted} teaching units")

    con.close()

    print("\n✔ Chunking completed")
    print(f"Inserted: {inserted}")
    print(f"Skipped:  {skipped}")


if __name__ == "__main__":
    main()
