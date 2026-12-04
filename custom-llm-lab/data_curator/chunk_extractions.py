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
import hashlib
import uuid
from pathlib import Path
from datetime import datetime, timezone

try:
    from semantic_chunker import semantic_chunks
except ImportError:  # pragma: no cover
    from .semantic_chunker import semantic_chunks

DB_PATH = Path("data_curator.db")

# Chunking parameters
MIN_CHARS = 400
MAX_CHARS = 900
OVERLAP_CHARS = 120


def chunk_text(text: str):
    """
    Chunk text using paragraph-aware splitting.
    """
    return [chunk["text"].strip() for chunk in semantic_chunks(text, MAX_CHARS, OVERLAP_CHARS) if chunk["text"].strip()]


def main():
    con = duckdb.connect(str(DB_PATH))

    rows = con.execute("""
        SELECT
            e.extraction_id,
            e.output_path,
            f.file_id,
            f.filename,
            f.path,
            f.sha256,
            e.extractor
        FROM extractions e
        JOIN files f ON e.file_id = f.file_id
        WHERE e.status = 'success'
    """).fetchall()

    inserted = 0
    skipped = 0

    for extraction_id, output_path, file_id, filename, source_path, source_sha256, extractor in rows:
        path = Path(output_path)
        if not path.exists():
            skipped += 1
            continue

        text = path.read_text(encoding="utf-8").strip()
        if len(text) < MIN_CHARS:
            skipped += 1
            continue

        chunks = [chunk for chunk in semantic_chunks(text, MAX_CHARS, OVERLAP_CHARS) if chunk["text"].strip()]

        for idx, chunk in enumerate(chunks, start=1):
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
                            "text": chunk["text"].strip(),
                            "source_extraction": str(extraction_id),
                            "source_path": str(source_path),
                            "source_file": filename,
                            "source_sha256": source_sha256 or hashlib.sha256(path.read_bytes()).hexdigest(),
                            "extraction_method": extractor or "unknown",
                            "char_start": chunk["char_start"],
                            "char_end": chunk["char_end"],
                            "chunk_index": idx,
                            "chunk_total": len(chunks),
                            "repair_status": "unchanged",
                    }),
                    datetime.now(timezone.utc),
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
