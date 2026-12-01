import json
import time
import uuid
import requests
from pathlib import Path
from tqdm import tqdm

from network_guard import guard_url

# ==============================
# CONFIG
# ==============================
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "mistral"

INPUT_FILE = Path("teaching_units.jsonl")
OUTPUT_FILE = Path("teaching_units_reviewed.jsonl")

SLEEP = 0.2
RETRY = 3


# ==============================
# PROMPT
# ==============================
SYSTEM_PROMPT = """
You are an expert AI engineering reviewer.

Your task is to critically evaluate teaching units
for training an advanced engineering assistant.

Be strict. Favor depth, correctness, and usefulness.
Return ONLY valid JSON.
"""

USER_PROMPT = """
Review the following teaching unit.

Evaluate:
- quality (0.0–1.0)
- clarity (0.0–1.0)
- engineering_value (0.0–1.0)
- redundancy_risk (0.0–1.0)
- decision: KEEP | IMPROVE | DROP
- short notes (1 sentence)

Return JSON only.

TEACHING UNIT:
<<<UNIT>>>
"""


# ==============================
def call_ollama(prompt):
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "system": SYSTEM_PROMPT,
        "stream": False,
    }
    r = requests.post(
        OLLAMA_URL,
        json=payload,
        timeout=600,
        allow_redirects=False,
    )
    r.raise_for_status()
    return r.json()["response"]


def safe_json(text):
    try:
        return json.loads(text)
    except Exception:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            try:
                return json.loads(text[start:end + 1])
            except Exception:
                return None
    return None


# ==============================
def main():
    assert INPUT_FILE.exists(), "Missing teaching_units.jsonl"
    global OLLAMA_URL
    OLLAMA_URL = guard_url(OLLAMA_URL, context="custom_llm_lab_teaching_unit_critic")

    seen_ids = set()
    if OUTPUT_FILE.exists():
        with OUTPUT_FILE.open("r", encoding="utf-8") as f:
            for line in f:
                try:
                    seen_ids.add(json.loads(line)["id"])
                except Exception:
                    pass

    out = OUTPUT_FILE.open("a", encoding="utf-8")
    kept = dropped = improved = 0

    with INPUT_FILE.open("r", encoding="utf-8") as f:
        for line in tqdm(f, desc="Critiquing Teaching Units"):
            unit = json.loads(line)

            if unit["id"] in seen_ids:
                continue

            prompt = USER_PROMPT.replace(
                "<<<UNIT>>>", json.dumps(unit, ensure_ascii=False, indent=2)
            )

            review = None
            for _ in range(RETRY):
                try:
                    raw = call_ollama(prompt)
                    review = safe_json(raw)
                    if isinstance(review, dict) and "decision" in review:
                        break
                except Exception:
                    time.sleep(1)

            if not review:
                continue

            decision = review.get("decision")
            if decision == "KEEP":
                kept += 1
            elif decision == "IMPROVE":
                improved += 1
            else:
                dropped += 1

            record = {
                **unit,
                "review": review,
            }

            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            time.sleep(SLEEP)

    out.close()

    print("--------------------------------------------------")
    print(f"KEPT:     {kept}")
    print(f"IMPROVE:  {improved}")
    print(f"DROPPED:  {dropped}")
    print(f"Output:   {OUTPUT_FILE}")
    print("Done.")


if __name__ == "__main__":
    main()
