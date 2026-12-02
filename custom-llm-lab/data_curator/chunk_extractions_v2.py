#!/usr/bin/env python3
"""
chunk_extractions_v2.py

Filesystem-aware Chunking:
- liest Text aus extractions.output_path
- erzeugt teaching_units (JSON content)
"""

import duckdb
import json
import hashlib
import uuid
from pathlib import Path
from datetime import datetime, timezone

try:
    from semantic_chunker import semantic_chunks
except ImportError:  # pragma: no cover
    from .semantic_chunker import semantic_chunks

DB_PATH = Path("data_curator.db")

# ---------------------------
# Chunking-Konfiguration
# ---------------------------
CHUNK_SIZE = 1200      # Zeichen
CHUNK_OVERLAP = 200    # Zeichen


def chunk_text(text: str):
    return semantic_chunks(text, CHUNK_SIZE, CHUNK_OVERLAP)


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
            output_path,
            f.filename,
            f.path,
            f.sha256
        FROM extractions
        JOIN files f ON f.file_id = extractions.file_id
        WHERE status = 'success'
          AND output_path IS NOT NULL
        """
    ).fetchall()

    inserted = 0
    skipped = 0
    batch = []

    for extraction_id, file_id, extractor, output_path, filename, source_path, source_sha256 in rows:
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
            ch = dict(ch)
            ch["source_extraction"] = str(extraction_id)
            ch["source_path"] = str(source_path)
            ch["source_file"] = filename
            ch["source_sha256"] = source_sha256 or hashlib.sha256(path.read_bytes()).hexdigest()
            ch["extraction_method"] = extractor or "unknown"
            ch["repair_status"] = "unchanged"
            batch.append(
                [
                    str(uuid.uuid4()),
                    file_id,
                    "text_chunk",
                    path.name,
                    json.dumps(ch, ensure_ascii=False),
                    datetime.now(timezone.utc),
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
