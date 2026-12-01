#!/usr/bin/env python3
"""
classify_llm.py – v4 (DATASET-CORRECT, FAST, QUIET)

- Course-first rules (videos & lessons are ALLOW)
- Aggressive BLOCK for piracy markers
- LLM only as last resort
- SQLite cache
- Resume-safe
- ollama serve (HTTP)
"""

import json
import time
import re
import sqlite3
import requests
from pathlib import Path
from typing import Dict, Iterable, Optional

from network_guard import guard_url

# =========================
# CONFIG
# =========================

MODEL = "phi3:mini"
OLLAMA_URL = "http://localhost:11434/api/generate"
LLM_TIMEOUT = 120

DATA_FILE = Path("scan_index.jsonl")
OUT_FILE = Path("classified.jsonl")
CACHE_DB = Path("llm_cache.db")

# =========================
# EXTENSIONS
# =========================

ALLOW_VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov"}
ALLOW_DOC_EXT = {
    ".pdf", ".html", ".htm", ".md", ".ipynb",
    ".pptx", ".docx", ".xlsx", ".srt"
}
ARCHIVE_EXT = {".zip", ".rar", ".7z", ".tar", ".gz"}

# =========================
# KEYWORDS
# =========================

COURSE_KEYWORDS = {
    "course", "lesson", "module", "chapter",
    "day", "lecture", "part", "section",
    "introduction", "overview", "bonus",
}

BLOCK_STRINGS = {
    "downloaded from",
    "torrentgalaxy",
    "tutsnode",
    "tutsgalaxy",
    "[tgx]",
}

CRACK_KEYWORDS = {
    "crack", "keygen", "patched",
    "serial", "license key",
}

PIRACY_SITES = {
    "thepiratebay", "1337x", "rarbg", "yts",
}

# =========================
# PROMPT (LAST RESORT)
# =========================

PROMPT = (
    "Classify this file name:\n"
    "ALLOW, REVIEW, REVIEW_ARCHIVE, BLOCK\n\n"
    "File:\n"
)

# =========================
# CACHE
# =========================

def init_cache():
    with sqlite3.connect(CACHE_DB) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS cache (
                name TEXT PRIMARY KEY,
                decision TEXT
            )
        """)

def cache_get(name: str) -> Optional[str]:
    with sqlite3.connect(CACHE_DB) as db:
        r = db.execute("SELECT decision FROM cache WHERE name=?", (name,)).fetchone()
        return r[0] if r else None

def cache_set(name: str, decision: str):
    with sqlite3.connect(CACHE_DB) as db:
        db.execute(
            "INSERT OR REPLACE INTO cache (name, decision) VALUES (?, ?)",
            (name, decision),
        )

# =========================
# RULE CLASSIFIER
# =========================

def rule_classify(name: str) -> Optional[str]:
    lname = name.lower()
    ext = Path(name).suffix.lower()

    # Hard BLOCK
    if ext == ".url":
        return "BLOCK"

    if any(b in lname for b in BLOCK_STRINGS):
        return "BLOCK"

    if any(site in lname for site in PIRACY_SITES):
        return "BLOCK"

    # Crack indicators
    if any(k in lname for k in CRACK_KEYWORDS):
        return "REVIEW"

    # Videos = ALLOW (dataset!)
    if ext in ALLOW_VIDEO_EXT:
        return "ALLOW"

    # Docs & subtitles
    if ext in ALLOW_DOC_EXT:
        return "ALLOW"

    # Archives
    if ext in ARCHIVE_EXT:
        return "REVIEW_ARCHIVE"

    # Course wording fallback
    if any(k in lname for k in COURSE_KEYWORDS):
        return "ALLOW"

    return None

# =========================
# LLM
# =========================

def call_llm(name: str) -> str:
    r = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "prompt": PROMPT + name,
            "stream": False,
        },
        timeout=LLM_TIMEOUT,
        allow_redirects=False,
    )

    text = r.json().get("response", "").upper()
    for label in ("ALLOW", "REVIEW_ARCHIVE", "REVIEW", "BLOCK"):
        if label in text:
            return label
    return "REVIEW"

# =========================
# CLASSIFY
# =========================

def classify_name(name: str) -> str:
    cached = cache_get(name)
    if cached:
        return cached

    decision = rule_classify(name)
    if decision is None:
        decision = call_llm(name)

    cache_set(name, decision)
    return decision

# =========================
# IO
# =========================

def load_jsonl(path: Path) -> Iterable[Dict]:
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)

def load_done() -> set:
    if not OUT_FILE.exists():
        return set()
    done = set()
    with OUT_FILE.open("r", encoding="utf-8") as f:
        for line in f:
            try:
                done.add(json.loads(line)["name"])
            except Exception:
                pass
    return done

# =========================
# MAIN
# =========================

def main():
    init_cache()
    global OLLAMA_URL
    OLLAMA_URL = guard_url(OLLAMA_URL, context="custom_llm_lab_backup_classify_llm")

    done = load_done()
    items = list(load_jsonl(DATA_FILE))
    total = len(items)
    remaining = total - len(done)

    print(f"Model: {MODEL}")
    print(f"Total files: {total}")
    print(f"Remaining: {remaining}")
    print("-" * 80)

    start = time.time()
    processed = 0

    with OUT_FILE.open("a", encoding="utf-8") as out:
        for item in items:
            name = item.get("name", "")
            if name in done:
                continue

            decision = classify_name(name)
            item["decision"] = decision
            out.write(json.dumps(item, ensure_ascii=False) + "\n")
            out.flush()

            processed += 1
            elapsed = time.time() - start
            rate = processed / elapsed if elapsed else 0
            eta = (remaining - processed) / rate / 60 if rate else 0

            print(
                f"[{processed:6}/{remaining}] "
                f"{decision:15} "
                f"{name[:55]:55} "
                f"ETA {eta:6.1f}m"
            )

if __name__ == "__main__":
    main()
