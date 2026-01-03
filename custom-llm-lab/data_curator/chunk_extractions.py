#!/usr/bin/env python3
"""
chunk_extractions.py

Phase 1B: Chunking Layer
- Deterministisch
- Kein LLM
- Didaktisch sinnvolle Text-Chunks
"""

import duckdb
import json
import uuid
from pathlib import Path
from datetime import datetime, UTC

DB_PATH = Path("data_curator.db")

# Chunking parameters
MIN_CHARS = 400
MAX_CHARS = 900
OVERLAP_CHARS = 120


def chunk_text(text: str):
    """
    Chunk text using paragraph-aware splitting.
    """
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks = []

    current = ""
    for para in paragraphs:
        if len(current) + len(para) <= MAX_CHARS:
            current += ("\n\n" + para) if current else para
        else:
            if len(current) >= MIN_CHARS:
                chunks.append(current)
                current = para
            else:
                # force append if paragraph too large
                chunks.append(current + "\n\n" + para)
                current = ""

    if current and len(current) >= MIN_CHARS:
        chunks.append(current)

    # add overlap
    final_chunks = []
    for i, c in enumerate(chunks):
        if i > 0:
            overlap = chunks[i - 1][-OVERLAP_CHARS:]
            c = overlap + "\n\n" + c
        final_chunks.append(c)

    return final_chunks


def main():
    con = duckdb.connect(str(DB_PATH))

    rows = con.execute("""
        SELECT
            e.extraction_id,
            e.output_path,
            f.file_id,
            f.filename
        FROM extractions e
        JOIN files f ON e.file_id = f.file_id
        WHERE e.status = 'success'
    """).fetchall()

    inserted = 0
    skipped = 0

    for extraction_id, output_path, file_id, filename in rows:
        path = Path(output_path)
        if not path.exists():
            skipped += 1
            continue

        text = path.read_text(encoding="utf-8").strip()
        if len(text) < MIN_CHARS:
            skipped += 1
            continue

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
                    filename,
                    json.dumps({
                        "text": chunk,
                        "chunk_index": idx,
                        "source_extraction": str(extraction_id)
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
