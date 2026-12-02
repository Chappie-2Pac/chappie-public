#!/usr/bin/env python3

import json
import duckdb
from pathlib import Path
from datetime import datetime, timezone
import uuid
import os

DB_PATH = "data_curator.db"
INPUT_FILE = Path("extracted_text.jsonl")
OUTPUT_DIR = Path("extracted_outputs")
OUTPUT_DIR.mkdir(exist_ok=True)


def get_or_create_file(con, path):
    path = os.path.abspath(path)
    p = Path(path)

    row = con.execute(
        "SELECT file_id FROM files WHERE path = ?",
        [path],
    ).fetchone()

    if row:
        return row[0]

    file_id = str(uuid.uuid4())

    stat = p.stat()

    con.execute(
        """
        INSERT INTO files (
            file_id,
            path,
            filename,
            extension,
            size_bytes,
            created_at,
            modified_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            file_id,
            path,
            p.name,
            p.suffix.lstrip("."),
            stat.st_size,
            datetime.fromtimestamp(stat.st_mtime, timezone.utc),
            datetime.fromtimestamp(stat.st_mtime, timezone.utc),
        ],
    )

    return file_id


def ingest():
    con = duckdb.connect(DB_PATH)

    inserted = 0
    skipped = 0

    with INPUT_FILE.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                skipped += 1
                continue

            name = item.get("name")
            text = item.get("text")

            if not name or not text:
                skipped += 1
                continue

            # Schreibe Text auf Disk
            out_path = OUTPUT_DIR / f"{Path(name).stem}.txt"
            out_path.write_text(text, encoding="utf-8")

            # File-Entry für Output-Datei
            file_id = get_or_create_file(con, out_path)

            con.execute(
                """
                INSERT INTO extractions (
                    extraction_id,
                    file_id,
                    extractor,
                    status,
                    extracted_chars,
                    output_path,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    str(uuid.uuid4()),
                    file_id,
                    "jsonl_import",
                    "ok",
                    len(text),
                    str(out_path),
                    datetime.now(timezone.utc),
                ],
            )

            inserted += 1

            if inserted % 500 == 0:
                print(f"[+] Inserted {inserted} extractions")

    con.execute(
        """
        INSERT INTO system_events (event_id, event_type, payload, created_at)
        VALUES (?, ?, ?, ?)
        """,
        [
            str(uuid.uuid4()),
            "ingest_extracted_text_completed",
            json.dumps({"inserted": inserted, "skipped": skipped}),
            datetime.now(timezone.utc),
        ],
    )

    con.close()

    print("\n✔ Ingest completed")
    print(f"Inserted: {inserted}")
    print(f"Skipped:  {skipped}")


if __name__ == "__main__":
    ingest()
