import json
import uuid
import time
import requests
from pathlib import Path
from tqdm import tqdm
from typing import Optional

from network_guard import guard_url

# ==============================
# CONFIG
# ==============================
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "mistral"

INPUT_FILE = Path("extracted_text.jsonl")
OUTPUT_FILE = Path("teaching_units.jsonl")

MAX_CHARS = 12000
SOURCE_EXCERPT_CHARS = 2000
SLEEP_BETWEEN = 0.3
RETRY_LIMIT = 3


# ==============================
# PROMPTS
# ==============================
SYSTEM_PROMPT = """
You are an expert AI engineering educator.

Extract structured TEACHING UNITS from technical content.

Return ONLY valid JSON.
Each teaching unit MUST be a JSON object.
"""

USER_PROMPT_TEMPLATE = """
Extract teaching units from the following content.

Each teaching unit must contain:
- type (Concept, Mechanism, Procedure, Comparison, Design, Debug, Meta)
- topic
- core_idea
- difficulty (beginner | intermediate | advanced)
- why_it_matters
- key_points (list of concrete facts from the text)
- suggested_tools (list)
- suggested_languages (list)
- hardware_relevance (list)

Return a JSON ARRAY of objects. No prose.

CONTENT:
<<<TEXT>>>
"""


# ==============================
# HELPERS
# ==============================
def call_ollama(prompt: str) -> str:
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "system": SYSTEM_PROMPT,
        "stream": False,
    }
    r = requests.post(OLLAMA_URL, json=payload, timeout=600)
    r.raise_for_status()
    return r.json()["response"]


def safe_json_load(text: str):
    try:
        return json.loads(text)
    except Exception:
        start = text.find("[")
        end = text.rfind("]")
        if start != -1 and end != -1:
            try:
                return json.loads(text[start:end + 1])
            except Exception:
                return None
    return None


def valid_unit(u):
    if not isinstance(u, dict):
        return False
    return "type" in u and "core_idea" in u


# ==============================
# RESUME HELPERS
# ==============================
def _source_key(source_path: str, chunk_index: Optional[int]) -> str:
    if chunk_index is None:
        return source_path
    return f"{source_path}::chunk_{int(chunk_index)}"


# ==============================
# MAIN
# ==============================
def main():
    assert INPUT_FILE.exists(), "Missing extracted_text.jsonl"
    global OLLAMA_URL
    OLLAMA_URL = guard_url(
        OLLAMA_URL, context="custom_llm_lab_teaching_unit_extractor"
    )

    processed_sources: set[str] = set()
    if OUTPUT_FILE.exists():
        with OUTPUT_FILE.open("r", encoding="utf-8") as f:
            for line in f:
                try:
                    payload = json.loads(line)
                    src_path = payload.get("source_path")
                    if not src_path:
                        continue
                    chunk_index = payload.get("chunk_index")
                    processed_sources.add(_source_key(src_path, chunk_index))
                except Exception:
                    pass

    out = OUTPUT_FILE.open("a", encoding="utf-8")

    written = 0
    skipped_docs = 0

    with INPUT_FILE.open("r", encoding="utf-8") as f:
        for idx, line in enumerate(tqdm(f, desc="Teaching Unit Extraction")):
            item = json.loads(line)
            src_path = item.get("path")
            chunk_index = item.get("chunk_index")
            chunk_count = item.get("chunk_count")
            if not src_path:
                continue

            if _source_key(src_path, chunk_index) in processed_sources:
                continue

            text = item.get("text", "").strip()
            if len(text) < 300:
                skipped_docs += 1
                continue

            text = text[:MAX_CHARS]
            prompt = USER_PROMPT_TEMPLATE.replace("<<<TEXT>>>", text)

            parsed = None
            for _ in range(RETRY_LIMIT):
                try:
                    raw = call_ollama(prompt)
                    parsed = safe_json_load(raw)
                    if isinstance(parsed, list):
                        break
                except Exception:
                    time.sleep(1)

            if not isinstance(parsed, list):
                skipped_docs += 1
                continue

            units_written = 0
            for unit in parsed:
                if not valid_unit(unit):
                    continue

                record = {
                    "id": str(uuid.uuid4()),
                    "type": unit.get("type"),
                    "topic": unit.get("topic"),
                    "core_idea": unit.get("core_idea"),
                    "difficulty": unit.get("difficulty"),
                    "why_it_matters": unit.get("why_it_matters"),
                    "key_points": unit.get("key_points", []),
                    "tools": unit.get("suggested_tools", []),
                    "languages": unit.get("suggested_languages", []),
                    "hardware_relevance": unit.get("hardware_relevance", []),
                    "source_file": item.get("name"),
                    "source_path": src_path,
                    "source_excerpt": text[:SOURCE_EXCERPT_CHARS].strip(),
                    "confidence": 0.5,
                }
                if chunk_index is not None:
                    record["chunk_index"] = int(chunk_index)
                if chunk_count is not None:
                    record["chunk_count"] = int(chunk_count)

                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                written += 1
                units_written += 1

            if units_written:
                processed_sources.add(_source_key(src_path, chunk_index))
            else:
                skipped_docs += 1
            time.sleep(SLEEP_BETWEEN)

    out.close()

    print("--------------------------------------------------")
    print(f"Teaching units written: {written}")
    print(f"Documents skipped:      {skipped_docs}")
    print(f"Output:                {OUTPUT_FILE}")
    print("Done.")


if __name__ == "__main__":
    main()
