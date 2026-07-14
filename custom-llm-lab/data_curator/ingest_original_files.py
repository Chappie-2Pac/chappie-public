#!/usr/bin/env python3
"""
ingest_original_files.py

Phase 1A – Physical Data Layer
Registriert Originaldateien aus extracted_text.jsonl in der files-Tabelle.

- idempotent (keine Duplikate)
- KEINE Textverarbeitung
- KEINE Extraktionen
"""

import json
import uuid
import hashlib
from pathlib import Path
from datetime import datetime, timezone

import duckdb

DB_PATH = Path("data_curator.db")
JSONL_PATH = Path("extracted_text.jsonl")


def sha256_of_file(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def ingest():
    if not JSONL_PATH.exists():
        raise FileNotFoundError(f"{JSONL_PATH} not found")

    con = duckdb.connect(str(DB_PATH))

    inserted = 0
    skipped = 0

    with JSONL_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            obj = json.loads(line)

            original_path = Path(obj["path"])

            # Check if already exists
            exists = con.execute(
                "SELECT 1 FROM files WHERE path = ? LIMIT 1",
                [str(original_path)],
            ).fetchone()

            if exists:
                skipped += 1
                continue

            if original_path.exists():
                stat = original_path.stat()
                size = stat.st_size
                created = datetime.fromtimestamp(stat.st_ctime, tz=timezone.utc)
                modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
                sha256 = sha256_of_file(original_path)
            else:
                # File missing on disk (still register it)
                size = None
                created = None
                modified = None
                sha256 = None

            con.execute(
                """
                INSERT INTO files (
                    file_id,
                    path,
                    filename,
                    extension,
                    size_bytes,
                    sha256,
                    created_at,
                    modified_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    str(uuid.uuid4()),
                    str(original_path),
                    original_path.name,
                    original_path.suffix.lstrip("."),
                    size,
                    sha256,
                    created,
                    modified,
                ],
            )

            inserted += 1

            if inserted % 500 == 0:
                print(f"[+] Inserted {inserted} original files")

    con.close()

    print("\n✔ Original file ingest completed")
    print(f"Inserted: {inserted}")
    print(f"Skipped:  {skipped}")


if __name__ == "__main__":
    ingest()
