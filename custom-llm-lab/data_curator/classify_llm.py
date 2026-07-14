#!/usr/bin/env python3
"""
classify_llm.py – v5.1 (RULES ONLY, FAST, DATASET-CLEAN)

- No LLM
- Deterministic rules
- Extremely fast
- Resume-safe
- Audio / ISO / URL = BLOCK
"""

import json
import time
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, Optional

# =========================
# FILES
# =========================

DATA_FILE = Path("scan_index.jsonl")
OUT_FILE = Path("classified.jsonl")
CACHE_DB = Path("rule_cache.db")

# =========================
# EXTENSIONS
# =========================

VIDEO_EXT = {
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv"
}

DOC_EXT = {
    ".pdf", ".html", ".htm", ".md", ".ipynb",
    ".pptx", ".ppt", ".docx", ".xlsx", ".csv",
    ".srt", ".vtt",
    ".py", ".js", ".ts", ".tsx", ".jsx",
    ".java", ".kt", ".scala", ".go", ".rs",
    ".c", ".h", ".cpp", ".hpp", ".cs",
    ".rb", ".php", ".lua", ".sh", ".ps1",
    ".sql", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".json",
}

ARCHIVE_EXT = {
    ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"
}

# Hard BLOCK formats
BLOCK_EXT = {
    ".url",
    ".mp3", ".flac", ".wav", ".aac", ".ogg", ".m4a",
    ".iso", ".img", ".bin", ".cue",
    ".exe", ".msi", ".apk",
    ".pyc", ".pyo", ".class",
    ".o", ".obj", ".so", ".dll", ".dylib", ".a", ".lib",
    ".dat",
}

# =========================
# KEYWORDS
# =========================

COURSE_KEYWORDS = {
    "course", "lesson", "module", "chapter",
    "day", "lecture", "part", "section",
    "introduction", "overview", "bonus",
    "tutorial", "training", "workshop",
}

BLOCK_STRINGS = {
    "downloaded from",
    "torrentgalaxy",
    "tutsnode",
    "tutsgalaxy",
    "thepiratebay",
    "1337x",
    "rarbg",
    "[tgx]",
}

BLOCK_NAMES = {
    "inbox_manifest.json",
    "package-lock.json",
}

REVIEW_KEYWORDS = {
    "crack", "keygen", "patched",
    "serial", "license key",
    "activation", "bypass",
}

# =========================
# CACHE
# =========================

@dataclass
class CacheState:
    cache: Dict[str, str]
    pending: list[tuple[str, str]]


def init_cache(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS cache (
            name TEXT PRIMARY KEY,
            decision TEXT
        )
        """
    )
    db.commit()


def load_cache(db: sqlite3.Connection) -> CacheState:
    cache: Dict[str, str] = {}
    try:
        for name, decision in db.execute("SELECT name, decision FROM cache"):
            cache[str(name)] = str(decision)
    except sqlite3.Error:
        cache = {}
    return CacheState(cache=cache, pending=[])


def flush_cache(db: sqlite3.Connection, pending: list[tuple[str, str]]) -> None:
    if not pending:
        return
    db.executemany(
        "INSERT OR REPLACE INTO cache (name, decision) VALUES (?, ?)",
        pending,
    )
    db.commit()

# =========================
# RULE CLASSIFIER
# =========================

def rule_classify(name: str) -> str:
    lname = name.lower()
    ext = Path(name).suffix.lower()

    if lname in BLOCK_NAMES:
        return "BLOCK"

    # --- HARD BLOCK BY EXT ---
    if ext in BLOCK_EXT:
        return "BLOCK"

    # --- HARD BLOCK BY STRING ---
    for s in BLOCK_STRINGS:
        if s in lname:
            return "BLOCK"

    # --- REVIEW (LEGAL RISK) ---
    for k in REVIEW_KEYWORDS:
        if k in lname:
            return "REVIEW"

    # --- ARCHIVES ---
    if ext in ARCHIVE_EXT:
        return "REVIEW_ARCHIVE"

    # --- CLEAR ALLOW ---
    if ext in VIDEO_EXT:
        return "ALLOW"

    if ext in DOC_EXT:
        return "ALLOW"

    for k in COURSE_KEYWORDS:
        if k in lname:
            return "ALLOW"

    # --- DEFAULT ---
    return "ALLOW"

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
    db = sqlite3.connect(CACHE_DB)
    init_cache(db)
    state = load_cache(db)

    done = load_done()
    items = list(load_jsonl(DATA_FILE))
    total = len(items)
    remaining = total - len(done)

    print("Classifier: RULES ONLY v5.1")
    print(f"Total files: {total}")
    print(f"Remaining:   {remaining}")
    print("-" * 80)

    start = time.time()
    processed = 0

    log_every = 200
    with OUT_FILE.open("a", encoding="utf-8") as out:
        for item in items:
            name = item.get("name", "")
            if not name or name in done:
                continue

            cached = state.cache.get(name)
            decision = cached if cached else rule_classify(name)
            if not cached:
                state.cache[name] = decision
                state.pending.append((name, decision))
                if len(state.pending) >= 500:
                    flush_cache(db, state.pending)
                    state.pending = []

            item["decision"] = decision
            out.write(json.dumps(item, ensure_ascii=False) + "\n")

            processed += 1
            elapsed = time.time() - start
            rate = processed / elapsed if elapsed else 0
            eta = (remaining - processed) / rate / 60 if rate else 0

            if processed == 1 or processed % log_every == 0:
                print(
                    f"[{processed:6}/{remaining}] "
                    f"{decision:15} "
                    f"{name[:55]:55} "
                    f"ETA {eta:6.1f}m"
                )
        flush_cache(db, state.pending)
    db.close()

if __name__ == "__main__":
    main()
