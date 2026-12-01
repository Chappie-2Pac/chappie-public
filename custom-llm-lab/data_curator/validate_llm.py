#!/usr/bin/env python3
"""
validate_llm.py – LLM validation pass for dataset curation

- Only validates REVIEW / REVIEW_ARCHIVE
- KEEP or CHANGE:<LABEL>
- Resume-safe
- SQLite cache
- ollama serve (HTTP)
"""

import json
import time
import sqlite3
import requests
from pathlib import Path
from typing import Optional

from network_guard import guard_url

# =========================
# CONFIG
# =========================

MODEL = "phi3:mini"
OLLAMA_URL = "http://localhost:11434/api/generate"
TIMEOUT = 120

IN_FILE = Path("classified.jsonl")
OUT_FILE = Path("classified_verified.jsonl")
CACHE_DB = Path("llm_validate_cache.db")

VALIDATE_LABELS = {"REVIEW", "REVIEW_ARCHIVE"}
FINAL_LABELS = {"ALLOW", "REVIEW", "REVIEW_ARCHIVE", "BLOCK"}

# =========================
# PROMPT
# =========================

PROMPT = """You are validating a dataset for training a general-purpose LLM.

File name:
"{name}"

Current decision: {decision}

Rules:
- Educational course material → ALLOW
- Videos, lessons, slides, PDFs → ALLOW
- Piracy, cracks, redirects → BLOCK
- Archives with unknown content → REVIEW_ARCHIVE

Respond with EXACTLY one of:
KEEP
CHANGE:ALLOW
CHANGE:REVIEW
CHANGE:REVIEW_ARCHIVE
CHANGE:BLOCK
"""

# =========================
# CACHE
# =========================

def init_cache():
    with sqlite3.connect(CACHE_DB) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS cache (
                name TEXT PRIMARY KEY,
                result TEXT
            )
        """)

def cache_get(name: str) -> Optional[str]:
    with sqlite3.connect(CACHE_DB) as db:
        r = db.execute(
            "SELECT result FROM cache WHERE name=?",
            (name,),
        ).fetchone()
        return r[0] if r else None

def cache_set(name: str, result: str):
    with sqlite3.connect(CACHE_DB) as db:
        db.execute(
            "INSERT OR REPLACE INTO cache (name, result) VALUES (?, ?)",
            (name, result),
        )

# =========================
# LLM CALL
# =========================

def call_llm(name: str, decision: str) -> str:
    r = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "prompt": PROMPT.format(name=name, decision=decision),
            "temperature": 0,
            "stream": False,
        },
        timeout=TIMEOUT,
        allow_redirects=False,
    )

    text = r.json().get("response", "").strip().upper()
    return text

def parse_response(text: str, current: str) -> str:
    if text == "KEEP":
        return current
    if text.startswith("CHANGE:"):
        new = text.split(":", 1)[1]
        if new in FINAL_LABELS:
            return new
    return current  # safe fallback

# =========================
# MAIN
# =========================

def main():
    init_cache()
    global OLLAMA_URL
    OLLAMA_URL = guard_url(OLLAMA_URL, context="custom_llm_lab_validate_llm")

    total = 0
    validated = 0
    changed = 0
    start = time.time()

    with IN_FILE.open("r", encoding="utf-8") as inp, \
         OUT_FILE.open("w", encoding="utf-8") as out:

        for line in inp:
            if not line.strip():
                continue

            item = json.loads(line)
            name = item.get("name", "")
            decision = item.get("decision")

            total += 1

            # Only validate REVIEW categories
            if decision not in VALIDATE_LABELS:
                out.write(json.dumps(item, ensure_ascii=False) + "\n")
                continue

            cached = cache_get(name)
            if cached:
                new_decision = cached
            else:
                response = call_llm(name, decision)
                new_decision = parse_response(response, decision)
                cache_set(name, new_decision)

            if new_decision != decision:
                item["decision_original"] = decision
                item["decision"] = new_decision
                item["llm_changed"] = True
                changed += 1
            else:
                item["llm_changed"] = False

            validated += 1
            out.write(json.dumps(item, ensure_ascii=False) + "\n")
            out.flush()

            elapsed = time.time() - start
            rate = validated / elapsed if elapsed else 0

            print(
                f"[{validated:6}] "
                f"{decision:14} → {new_decision:14} "
                f"{name[:50]:50} "
                f"{rate:4.1f}/s"
            )

    print("-" * 80)
    print(f"Total items:     {total}")
    print(f"Validated:       {validated}")
    print(f"Changed:         {changed}")
    print(f"Change rate:     {changed / max(validated,1) * 100:.2f}%")

if __name__ == "__main__":
    main()
