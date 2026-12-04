#!/usr/bin/env python3
"""
drop_redundant_teaching_units.py

Erkennt redundante Teaching Units via Shingling + Jaccard
und droppt schwächere Duplikate.
"""

import duckdb
import json
import re
from itertools import combinations
from uuid import uuid4
from datetime import datetime, timezone

DB_PATH = "data_curator.db"

MIN_TEXT_LEN = 300
JACCARD_THRESHOLD = 0.82


def normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^a-z0-9 ]", "", text)
    return text.strip()


def shingles(text: str, k: int = 5) -> set[str]:
    words = text.split()
    if len(words) < k:
        return set()
    return {" ".join(words[i:i+k]) for i in range(len(words) - k + 1)}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def main():
    con = duckdb.connect(DB_PATH)

    rows = con.execute(
        """
        WITH latest_reviews AS (
            SELECT unit_id, decision
            FROM teaching_unit_reviews
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY unit_id
                ORDER BY created_at DESC NULLS LAST,
                         CAST(review_id AS VARCHAR) DESC NULLS LAST
            ) = 1
        )
        SELECT u.unit_id, u.content
        FROM teaching_units u
        LEFT JOIN latest_reviews r USING(unit_id)
        WHERE u.unit_type = 'curated'
          AND (r.decision IS NULL OR r.decision != 'drop')
        """
    ).fetchall()

    units = []

    for unit_id, content_json in rows:
        try:
            content = json.loads(content_json)
        except Exception:
            continue

        text = content.get("text") or content.get("core_idea", "")
        if not text or len(text) < MIN_TEXT_LEN:
            continue

        norm = normalize(text)
        sh = shingles(norm)

        if sh:
            units.append({
                "unit_id": unit_id,
                "text": text,
                "shingles": sh,
                "length": len(text),
            })

    print(f"[+] Loaded {len(units)} units for redundancy check")

    dropped = set()

    for a, b in combinations(units, 2):
        if a["unit_id"] in dropped or b["unit_id"] in dropped:
            continue

        sim = jaccard(a["shingles"], b["shingles"])
        if sim < JACCARD_THRESHOLD:
            continue

        # Gewinner bestimmen (längerer Text gewinnt)
        keep, drop = (a, b) if a["length"] >= b["length"] else (b, a)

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
                drop["unit_id"],
                "drop",
                0.4,
                0.4,
                0.3,
                0.95,
                f"rule:redundant_cluster keep={keep['unit_id']}",
                datetime.now(timezone.utc),
            ),
        )

        dropped.add(drop["unit_id"])

    con.close()

    print(f"✔ Dropped {len(dropped)} redundant teaching units")


if __name__ == "__main__":
    main()
