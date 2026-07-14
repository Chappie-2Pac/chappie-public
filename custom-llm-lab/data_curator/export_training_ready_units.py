#!/usr/bin/env python3
"""
export_training_ready_units.py

Exportiert trainingsreife Teaching Units im Hybrid-Format (Meta + Text)
für lokales LLM-Training (z.B. Mistral 7B Instruct).

Filterlogik:
A) decision = 'keep'
B) decision = 'revise' AND quality >= 0.6 AND engineering_value >= 0.5
   AND NOT intro/outro/meta
C) ALLE unit_type = 'curated'

Maximale Textlänge: 2048 Zeichen
"""

import duckdb
import json
from pathlib import Path

DB_PATH = "data_curator.db"
OUT_PATH = Path("training_ready_units.jsonl")
MAX_CHARS = 2048


def main():
    con = duckdb.connect(DB_PATH)

    rows = con.execute(
        """
        SELECT
            u.unit_id,
            u.unit_type,
            u.topic,
            u.content,
            r.decision,
            r.quality,
            r.engineering_value,
            r.notes
        FROM teaching_units u
        LEFT JOIN teaching_unit_reviews r
            ON u.unit_id = r.unit_id
        WHERE
            (
                r.decision = 'keep'
                OR (
                    r.decision = 'revise'
                    AND r.quality >= 0.6
                    AND r.engineering_value >= 0.5
                    AND (r.notes IS NULL OR r.notes NOT LIKE 'rule:intro%')
                )
                OR u.unit_type = 'curated'
            )
        """
    ).fetchall()

    print(f"[+] Selected {len(rows)} teaching units for export")

    written = 0

    with OUT_PATH.open("w", encoding="utf-8") as f:
        for (
            unit_id,
            unit_type,
            topic,
            content,
            decision,
            quality,
            engineering_value,
            notes,
        ) in rows:

            # content kann JSON-String oder dict sein
            if isinstance(content, str):
                try:
                    content_obj = json.loads(content)
                except json.JSONDecodeError:
                    continue
            elif isinstance(content, dict):
                content_obj = content
            else:
                continue

            text = content_obj.get("text", "")
            if not text:
                continue

            text = text.strip()
            if len(text) > MAX_CHARS:
                text = text[:MAX_CHARS]

            record = {
                "id": str(unit_id),
                "type": unit_type,
                "topic": topic,
                "difficulty": content_obj.get("difficulty"),
                "quality": quality,
                "engineering_value": engineering_value,
                "decision": decision,
                "text": text,
                "source": {
                    "file": content_obj.get("source_file"),
                    "path": content_obj.get("source_path"),
                },
                "tags": content_obj.get("tags", []),
            }

            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            written += 1

    con.close()

    print(f"✔ Export completed")
    print(f"Written: {written}")
    print(f"File: {OUT_PATH.resolve()}")


if __name__ == "__main__":
    main()
