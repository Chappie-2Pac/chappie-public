#!/usr/bin/env python3
"""
teaching_unit_critic_llm_local.py

Phase 2A:
LLM-based critic using local Mistral 7B Instruct (Ollama)
"""

import duckdb
import json
import requests
from uuid import uuid4
from datetime import datetime, timezone

from network_guard import guard_url

DB_PATH = "data_curator.db"
BATCH_SIZE = 50

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "mistral:7b-instruct"


# ---------------------------------------------------------------------
# LLM Call
# ---------------------------------------------------------------------

def call_llm(text: str) -> dict:
    prompt = f"""
You are a strict technical content reviewer.

Evaluate the following teaching unit.

Return ONLY valid JSON in this schema:

{{
  "decision": "keep" | "revise" | "drop",
  "quality": number between 0 and 1,
  "engineering_value": number between 0 and 1,
  "clarity": number between 0 and 1,
  "reason": "short explanation"
}}

Teaching unit text:
\"\"\"
{text}
\"\"\"
"""

    resp = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL_NAME,
            "prompt": prompt,
            "stream": False,
        },
        timeout=120,
        allow_redirects=False,
    )

    resp.raise_for_status()
    raw = resp.json()["response"]

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {
            "decision": "revise",
            "quality": 0.3,
            "engineering_value": 0.3,
            "clarity": 0.3,
            "reason": "LLM output parse failure",
        }


# ---------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------

def main():
    global OLLAMA_URL
    OLLAMA_URL = guard_url(
        OLLAMA_URL, context="custom_llm_lab_teaching_unit_critic_llm_local"
    )
    con = duckdb.connect(DB_PATH)

    units = con.execute(
        """
        SELECT u.unit_id, u.content
        FROM teaching_units u
        JOIN teaching_unit_reviews r USING(unit_id)
        WHERE r.decision = 'revise'
          AND u.unit_id NOT IN (
              SELECT unit_id FROM teaching_unit_reviews
              WHERE notes LIKE 'llm:%'
          )
        LIMIT ?
        """,
        [BATCH_SIZE],
    ).fetchall()

    if not units:
        print("✔ No revise-units left for LLM review")
        return

    reviews = []

    for unit_id, content in units:
        try:
            content_obj = json.loads(content)
        except Exception:
            content_obj = {}

        text = content_obj.get("text", "").strip()
        if not text:
            continue

        llm_result = call_llm(text)

        reviews.append((
            str(uuid4()),
            unit_id,
            llm_result.get("decision", "revise"),
            llm_result.get("quality", 0.3),
            llm_result.get("clarity", 0.3),
            llm_result.get("engineering_value", 0.3),
            None,
            f"llm: {llm_result.get('reason', '')}",
            datetime.now(timezone.utc),
        ))

        uid = str(unit_id)
        print(f"[LLM] {uid[:8]} → {llm_result.get('decision')}")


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
    print(f"✔ LLM reviewed {len(reviews)} units")


if __name__ == "__main__":
    main()
