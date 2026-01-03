#!/usr/bin/env python3
"""
ingest_teaching_units_jsonl.py

Importiert strukturierte Teaching Units aus teaching_units.jsonl
und wandelt sie in kuratierte Trainingseinheiten um.
"""

import json
import duckdb
from uuid import uuid4
from pathlib import Path
try:
    from datetime import datetime, UTC
except ImportError:
    from datetime import datetime, timezone

    UTC = timezone.utc

DB_PATH = "data_curator.db"
JSONL_PATH = Path("teaching_units.jsonl")
BATCH_SIZE = 200


def synthesize_text(obj: dict) -> str:
    """
    Baut einen hochwertigen Trainings-Text aus strukturierten Feldern.
    """
    parts = []

    if obj.get("topic"):
        parts.append(f"Topic: {obj['topic']}")

    if obj.get("core_idea"):
        parts.append(f"Core idea: {obj['core_idea']}")

    if obj.get("why_it_matters"):
        parts.append(f"Why it matters: {obj['why_it_matters']}")

    if obj.get("difficulty"):
        parts.append(f"Difficulty level: {obj['difficulty']}")

    return "\n\n".join(parts)


def ingest():
    if not JSONL_PATH.exists():
        raise FileNotFoundError(f"{JSONL_PATH} not found")

    con = duckdb.connect(DB_PATH)

    inserted = 0
    skipped = 0
    batch = []

    with JSONL_PATH.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                skipped += 1
                continue

            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                skipped += 1
                continue

            text = synthesize_text(obj)

            if not text.strip():
                skipped += 1
                continue

            content = {
                "text": text,
                "unit_schema": "structured_teaching_unit_v1",
                "source": "jsonl_import",
                "original_type": obj.get("type"),
                "difficulty": obj.get("difficulty"),
                "confidence": obj.get("confidence"),
                "source_file": obj.get("source_file"),
                "source_path": obj.get("source_path"),
                "raw": obj,
            }

            batch.append((
                str(uuid4()),          # unit_id
                None,                  # source_file
                "curated",             # unit_type
                obj.get("topic", "unknown"),
                json.dumps(content),
                datetime.now(UTC),
            ))

            if len(batch) >= BATCH_SIZE:
                con.executemany(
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
                    batch,
                )
                inserted += len(batch)
                print(f"[+] Inserted {inserted} curated units")
                batch.clear()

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
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            batch,
        )
        inserted += len(batch)

    con.close()

    print("\n✔ Curated Teaching Unit ingest completed")
    print(f"Inserted: {inserted}")
    print(f"Skipped:  {skipped}")


if __name__ == "__main__":
    ingest()
