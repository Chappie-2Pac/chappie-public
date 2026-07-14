#!/usr/bin/env python3
"""
chunk_extractions_v2.py

Filesystem-aware Chunking:
- liest Text aus extractions.output_path
- erzeugt teaching_units (JSON content)
"""

import duckdb
import json
import uuid
from pathlib import Path
from datetime import datetime, UTC

DB_PATH = Path("data_curator.db")

# ---------------------------
# Chunking-Konfiguration
# ---------------------------
CHUNK_SIZE = 1200      # Zeichen
CHUNK_OVERLAP = 200    # Zeichen


def chunk_text(text: str):
    chunks = []
    start = 0
    idx = 0

    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        chunk = text[start:end]

        if chunk.strip():
            chunks.append(
                {
                    "chunk_index": idx,
                    "char_start": start,
                    "char_end": end,
                    "text": chunk.strip(),
                }
            )

        idx += 1
        start += CHUNK_SIZE - CHUNK_OVERLAP

    return chunks


def ingest():
    con = duckdb.connect(str(DB_PATH))
    con.execute("INSTALL json;")
    con.execute("LOAD json;")

    # Alle Extractions mit Output-Datei
    rows = con.execute(
        """
        SELECT
            extraction_id,
            file_id,
            extractor,
            output_path
        FROM extractions
        WHERE status = 'success'
          AND output_path IS NOT NULL
        """
    ).fetchall()

    inserted = 0
    skipped = 0
    batch = []

    for extraction_id, file_id, extractor, output_path in rows:
        path = Path(output_path)

        if not path.exists():
            skipped += 1
            continue

        # Idempotenz: schon gechunked?
        exists = con.execute(
            """
            SELECT 1 FROM teaching_units
            WHERE source_file = ?
              AND unit_type = 'text_chunk'
            LIMIT 1
            """,
            [file_id],
        ).fetchone()

        if exists:
            skipped += 1
            continue

        text = path.read_text(encoding="utf-8", errors="ignore")
        chunks = chunk_text(text)

        for ch in chunks:
            batch.append(
                [
                    str(uuid.uuid4()),
                    file_id,
                    "text_chunk",
                    path.name,
                    json.dumps(ch, ensure_ascii=False),
                    datetime.now(UTC),
                ]
            )

        inserted += len(chunks)

        if inserted % 500 == 0:
            print(f"[+] Prepared {inserted} chunks")

    if batch:
        con.executemany(
            """
            INSERT INTO teaching_units (
                unit_id,
                source_file,
                unit_type,
                topic,
                content,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            batch,
        )

    con.close()

    print("\n✔ Chunking completed")
    print(f"Inserted: {inserted}")
    print(f"Skipped:  {skipped}")


if __name__ == "__main__":
    ingest()
