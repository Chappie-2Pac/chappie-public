#!/usr/bin/env python3
"""
downgrade_intro_outro_units.py

Markiert Intro / Outro / Meta Teaching Units automatisch als "revise"
basierend auf Heuristiken (Keywords + Meta-Typen).
"""

import duckdb
import json
from uuid import uuid4
from datetime import datetime, timezone

DB_PATH = "data_curator.db"

INTRO_KEYWORDS = [
    "welcome to",
    "thank you for enrolling",
    "congratulations",
    "you have completed",
    "course overview",
    "this course explores",
    "specialization",
    "certification",
    "exam prep",
    "now you can enroll",
    "recap what you learned",
]

META_TYPES = {"course", "meta"}


def is_intro_outro(content: dict) -> bool:
    text = content.get("text", "").lower()

    for kw in INTRO_KEYWORDS:
        if kw in text:
            return True

    original_type = str(content.get("original_type", "")).lower()
    if original_type in META_TYPES:
        return True

    topic = str(content.get("raw", {}).get("topic", "")).lower()
    if any(t in topic for t in ["course", "overview", "certification"]):
        return True

    return False


def main():
    con = duckdb.connect(DB_PATH)

    units = con.execute(
        """
        SELECT unit_id, content
        FROM teaching_units
        WHERE unit_type = 'curated'
        """
    ).fetchall()

    downgraded = 0

    for unit_id, content_json in units:
        try:
            content = json.loads(content_json)
        except Exception:
            continue

        if not is_intro_outro(content):
            continue

        # Prüfen, ob schon ein Review existiert
        existing = con.execute(
            """
            SELECT decision
            FROM teaching_unit_reviews
            WHERE unit_id = ?
            ORDER BY created_at DESC NULLS LAST,
                     CAST(review_id AS VARCHAR) DESC NULLS LAST
            LIMIT 1
            """,
            (unit_id,),
        ).fetchone()

        if existing and existing[0] == "drop":
            continue  # nicht überschreiben

        con.execute(
            """
            INSERT INTO teaching_unit_reviews (
                review_id,
                unit_id,
                decision,
                quality,
                clarity,
                engineering_value,
                redundancy,
                notes,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid4()),
                unit_id,
                "revise",
                0.6,
                0.3,
                0.1,
                0.9,
                "rule:intro_outro_meta",
                datetime.now(timezone.utc),
            ),
        )

        downgraded += 1

    con.close()

    print(f"✔ Downgraded {downgraded} intro/outro/meta units to revise")


if __name__ == "__main__":
    main()
