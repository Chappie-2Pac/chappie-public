#!/usr/bin/env python3
"""
chunk_extracted_jsonl.py

Phase 1B – Chunking direkt aus extracted_text.jsonl
Deterministisch, kein LLM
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
INPUT_JSONL = Path("extracted_text.jsonl")

MIN_CHARS = 400
MAX_CHARS = 900
OVERLAP_CHARS = 120


def chunk_text(text: str):
    return [chunk["text"].strip() for chunk in semantic_chunks(text, MAX_CHARS, OVERLAP_CHARS) if chunk["text"].strip()]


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

            source_path = str(obj.get("source_path") or path)
            source_file = str(obj.get("source_file") or name or Path(source_path).name)
            source_sha256 = str(obj.get("source_sha256") or "")
            if not source_sha256 and Path(source_path).is_file():
                source_sha256 = hashlib.sha256(Path(source_path).read_bytes()).hexdigest()
            semantic = semantic_chunks(text, MAX_CHARS, OVERLAP_CHARS)
            semantic = [chunk for chunk in semantic if chunk["text"].strip()]
            for idx, chunk in enumerate(semantic, start=1):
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
                            "text": chunk["text"].strip(),
                            "chunk_index": idx,
                            "chunk_total": len(semantic),
                            "source": path,
                            "source_path": source_path,
                            "source_file": source_file,
                            "source_sha256": source_sha256,
                            "extraction_method": str(obj.get("extraction_method") or "jsonl_input"),
                            "char_start": chunk["char_start"],
                            "char_end": chunk["char_end"],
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
