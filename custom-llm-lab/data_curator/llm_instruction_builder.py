import json
import time
import hashlib
import requests
from pathlib import Path
from typing import Dict

from network_guard import guard_url

# =========================
# CONFIG
# =========================
INPUT_FILE = Path("final_train.jsonl")              # aus pack_and_split.py (Train-Teil)
OUTPUT_FILE = Path("train_instr.jsonl")
CACHE_FILE = Path("instruction_cache.json")

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "mistral:7b-instruct"

MAX_RETRIES = 3
REQUEST_TIMEOUT = 120
SLEEP_BETWEEN_REQUESTS = 0.3

MIN_CHARS = 300
MAX_CHARS = 6000

# =========================
# PROMPTS
# =========================
SYSTEM_PROMPT = (
    "Du bist ein Experte für KI, Data Science, Machine Learning und Softwareentwicklung. "
    "Deine Aufgabe ist es, hochwertige, präzise Trainingsinstruktionen für ein Large Language Model zu erzeugen."
)

USER_PROMPT_TEMPLATE = """Erzeuge genau EINE fachlich präzise Instruktion, die zu folgendem Text passt.

Regeln:
- Keine Ja/Nein-Fragen
- Keine triviale Zusammenfassung
- Kein Bezug auf „den Text“
- Fokus auf Verstehen, Erklären, Strukturieren oder Anwenden
- Technisches Niveau: Fortgeschritten
- Eine klare Aufgabe, ein Satz

TEXT:
<<<
{chunk}
>>>
"""

# =========================
# HELPERS
# =========================
def sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def load_jsonl(path: Path):
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def append_jsonl(path: Path, obj: Dict):
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def load_cache() -> Dict[str, str]:
    if CACHE_FILE.exists():
        return json.load(CACHE_FILE.open("r", encoding="utf-8"))
    return {}


def save_cache(cache: Dict[str, str]):
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2))


def call_ollama(prompt: str) -> str:
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "system": SYSTEM_PROMPT,
        "stream": False,
        "options": {
            "temperature": 0.6,
            "top_p": 0.9,
            "num_predict": 128,
        },
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = requests.post(
                OLLAMA_URL,
                json=payload,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            )
            r.raise_for_status()
            data = r.json()
            return data["response"].strip()
        except Exception as e:
            if attempt == MAX_RETRIES:
                raise
            time.sleep(2 * attempt)

    raise RuntimeError("Unreachable")


# =========================
# MAIN
# =========================
def main():
    global OLLAMA_URL
    OLLAMA_URL = guard_url(OLLAMA_URL, context="custom_llm_lab_instruction_builder")
    cache = load_cache()
    processed = 0
    skipped = 0
    written = 0

    print("LLM Instruction Builder")
    print(f"Model: {MODEL_NAME}")
    print("------------------------------------------------------------")

    for item in load_jsonl(INPUT_FILE):
        text = item.get("text", "").strip()

        if len(text) < MIN_CHARS or len(text) > MAX_CHARS:
            skipped += 1
            continue

        h = sha1(text)

        if h in cache:
            instruction = cache[h]
        else:
            prompt = USER_PROMPT_TEMPLATE.format(chunk=text[:MAX_CHARS])
            instruction = call_ollama(prompt)

            # Basic sanity check
            if len(instruction) < 20 or instruction.endswith("?"):
                skipped += 1
                continue

            cache[h] = instruction
            save_cache(cache)
            time.sleep(SLEEP_BETWEEN_REQUESTS)

        out = {
            "instruction": instruction,
            "input": "",
            "output": text,
            "source": item.get("source", ""),
            "name": item.get("name", ""),
        }

        append_jsonl(OUTPUT_FILE, out)
        written += 1
        processed += 1

        if processed % 50 == 0:
            print(
                f"[{processed}] written={written} skipped={skipped} cache={len(cache)}"
            )

    print("------------------------------------------------------------")
    print(f"Processed: {processed}")
    print(f"Written:   {written}")
    print(f"Skipped:   {skipped}")
    print(f"Output:    {OUTPUT_FILE}")
    print("Done.")


if __name__ == "__main__":
    main()
