#!/usr/bin/env python3

import json
import duckdb
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = "data_curator.db"
JSONL_PATH = "extracted_text.jsonl"
BATCH_SIZE = 500


def ingest():
    con = duckdb.connect(DB_PATH)

    inserted = 0
    skipped = 0

    with open(JSONL_PATH, "r", encoding="utf-8") as f:
        batch = []

        for line_no, line in enumerate(f, start=1):
            obj = json.loads(line)

            original_path = obj.get("path")
            extracted_text = obj.get("text", "").strip()

            if not original_path or not extracted_text:
                skipped += 1
                continue

            # 1️⃣ lookup ORIGINAL file
            res = con.execute(
                "SELECT id FROM files WHERE path = ?",
                [original_path],
            ).fetchone()

            if not res:
                skipped += 1
                continue

            file_id = res[0]

            # 2️⃣ dedup check
            exists = con.execute(
                """
                SELECT 1 FROM extractions
                WHERE file_id = ?
                """,
                [file_id],
            ).fetchone()

            if exists:
                skipped += 1
                continue

            # 3️⃣ infer extractor
            p = original_path.lower()
            if p.endswith(".html"):
                extractor = "html"
            elif p.endswith(".pdf"):
                extractor = "pdf"
            else:
                extractor = "text"

            output_path = (
                Path("extracted_outputs")
                / (Path(original_path).stem + ".txt")
            ).as_posix()

            batch.append(
                (
                    file_id,
                    output_path,
                    extracted_text,
                    len(extracted_text),
                    extractor,
                    "ok",
                    datetime.now(timezone.utc).replace(tzinfo=None),
                )
            )

            # 4️⃣ batch insert
            if len(batch) >= BATCH_SIZE:
                con.executemany(
                    """
                    INSERT INTO extractions (
                        file_id,
                        output_path,
                        extracted_text,
                        extracted_chars,
                        extractor,
                        status,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    batch,
                )
                inserted += len(batch)
                batch.clear()

                if inserted % 1000 == 0:
                    print(f"[+] Inserted {inserted} extractions")

        # flush remainder
        if batch:
            con.executemany(
                """
                INSERT INTO extractions (
                    file_id,
                    output_path,
                    extracted_text,
                    extracted_chars,
                    extractor,
                    status,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                batch,
            )
            inserted += len(batch)

    con.close()

    print("\n✔ Extraction ingest v2 completed")
    print(f"Inserted: {inserted}")
    print(f"Skipped:  {skipped}")


if __name__ == "__main__":
    ingest()
