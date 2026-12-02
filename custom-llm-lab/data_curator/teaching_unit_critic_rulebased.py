#!/usr/bin/env python3
"""
teaching_unit_critic_rulebased.py

Phase 1C:
Deterministischer, erklärbarer Critic für Teaching Units
"""

import duckdb
import re
import json
from uuid import uuid4
from datetime import datetime, timezone

DB_PATH = "data_curator.db"
BATCH_SIZE = 200


# ---------------------------------------------------------------------
# Domain heuristics
# ---------------------------------------------------------------------

TECH_KEYWORDS = [
    "python", "def ", "class ", "import ",
    "rust", "c++", "api", "pipeline",
    "model", "training", "inference",
    "llm", "embedding", "vector",
    "whisper", "vosk", "unsloth",
    "n8n", "rag"
]

INTRO_PATTERNS = [
    "thank you for enrolling",
    "congratulations on reaching the end",
    "course overview",
    "certification",
    "specialization",
    "you can enroll in other courses",
    "exam prep",
]


# ---------------------------------------------------------------------
# Scoring functions
# ---------------------------------------------------------------------

def score_quality(text: str) -> float:
    length = len(text)
    if length < 200:
        return 0.1
    if length < 500:
        return 0.4
    if length < 1500:
        return 0.7
    return 0.9


def score_clarity(text: str) -> float:
    sentences = re.split(r"[.!?]", text)
    sentences = [s for s in sentences if s.strip()]
    if not sentences:
        return 0.1

    avg_len = sum(len(s) for s in sentences) / len(sentences)

    if avg_len < 40:
        return 0.9
    if avg_len < 80:
        return 0.7
    if avg_len < 120:
        return 0.4
    return 0.2


def score_engineering_value(text: str) -> float:
    t = text.lower()
    hits = sum(1 for kw in TECH_KEYWORDS if kw in t)

    if hits == 0:
        return 0.1
    if hits < 3:
        return 0.4
    if hits < 6:
        return 0.7
    return 0.9


def score_redundancy(text: str) -> float:
    # niedriger Score = hohe Redundanz
    if len(text) < 300:
        return 0.2
    return 0.8


# ---------------------------------------------------------------------
# Decision logic
# ---------------------------------------------------------------------

def decide(q, c, e, r) -> str:
    if e >= 0.7 and q >= 0.5:
        return "keep"
    if q >= 0.5 or e >= 0.4:
        return "revise"
    return "drop"


def is_course_meta(text: str) -> bool:
    t = text.lower()
    return any(p in t for p in INTRO_PATTERNS)


# ---------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------

def main():
    con = duckdb.connect(DB_PATH)

    units = con.execute(
        """
        SELECT unit_id, content
        FROM teaching_units
        WHERE unit_id NOT IN (
            SELECT unit_id FROM teaching_unit_reviews
        )
        LIMIT ?
        """,
        [BATCH_SIZE],
    ).fetchall()

    if not units:
        print("✔ No units left to review")
        return

    reviews = []

    for unit_id, content in units:

        # Content normalisieren (JSON / TEXT)
        if isinstance(content, str):
            try:
                content_obj = json.loads(content)
            except json.JSONDecodeError:
                content_obj = {}
        elif isinstance(content, dict):
            content_obj = content
        else:
            content_obj = {}

        text = content_obj.get("text", "").strip()

        q = score_quality(text)
        c = score_clarity(text)
        e = score_engineering_value(text)
        r = score_redundancy(text)

        decision = decide(q, c, e, r)

        notes = None

        # -------------------------------------------------------------
        # A) Intro / Outro / Course Meta Detection
        # -------------------------------------------------------------
        if is_course_meta(text) and decision == "keep":
            decision = "revise"
            notes = "course-meta detected (auto-downgrade)"

        reviews.append((
            str(uuid4()),
            unit_id,
            decision,
            q,
            c,
            e,
            r,
            notes,
            datetime.now(timezone.utc),
        ))

    con.executemany(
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
        reviews,
    )

    con.close()

    print(f"✔ Reviewed {len(reviews)} teaching units")


if __name__ == "__main__":
    main()
