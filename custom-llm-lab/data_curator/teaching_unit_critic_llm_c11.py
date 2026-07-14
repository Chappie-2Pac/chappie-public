#!/usr/bin/env python3
"""
teaching_unit_critic_llm_c11.py

C-v1.1:
LLM-based explanatory critic for Teaching Units
"""

import json
import duckdb
import torch
from uuid import uuid4
from datetime import datetime, UTC
from transformers import AutoTokenizer, AutoModelForCausalLM

# =======================
# CONFIG
# =======================

DB_PATH = "data_curator.db"
MODEL_DIR = "./mistral-7b-custom"
BATCH_SIZE = 25
MAX_NEW_TOKENS = 400

SYSTEM_PROMPT = """
You are an expert AI curriculum critic.

Your task:
Evaluate the following teaching unit for inclusion in a high-quality
LLM training curriculum.

Rules:
- Be strict but fair
- Prefer actionable, technical, concept-dense content
- Penalize introductions, marketing language, and summaries
- Output ONLY valid JSON

JSON schema:
{
  "decision": "keep | revise | drop",
  "critique_reason": "...",
  "strengths": ["..."],
  "weaknesses": ["..."],
  "suggested_fix": "...",
  "epistemic_density": 0.0
}
"""

# =======================
# MODEL LOADING
# =======================

print("[+] Loading model...")

tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR)
model = AutoModelForCausalLM.from_pretrained(
    MODEL_DIR,
    torch_dtype=torch.float16,
    device_map="auto",
)

model.eval()

# =======================
# HELPERS
# =======================

def build_prompt(text: str) -> str:
    return f"""<s>[INST]
{SYSTEM_PROMPT}

Teaching Unit:
{text}
[/INST]
"""

def run_critic(text: str) -> dict:
    prompt = build_prompt(text)

    inputs = tokenizer(prompt, return_tensors="pt").to(model.device)

    with torch.no_grad():
        output = model.generate(
            **inputs,
            max_new_tokens=MAX_NEW_TOKENS,
            temperature=0.2,
            do_sample=False,
        )

    decoded = tokenizer.decode(output[0], skip_special_tokens=True)

    # Try to extract JSON
    try:
        json_start = decoded.index("{")
        json_str = decoded[json_start:]
        return json.loads(json_str)
    except Exception:
        return {
            "decision": "revise",
            "critique_reason": "Failed to produce valid JSON.",
            "strengths": [],
            "weaknesses": ["Malformed model output"],
            "suggested_fix": "Rewrite content with clearer structure and examples.",
            "epistemic_density": 0.0,
        }

# =======================
# MAIN
# =======================

def main():
    con = duckdb.connect(DB_PATH)

    units = con.execute(
        """
        SELECT unit_id, content
        FROM teaching_units
        WHERE unit_id NOT IN (
            SELECT unit_id FROM teaching_unit_reviews
            WHERE notes LIKE 'c11:%'
        )
        LIMIT ?
        """,
        [BATCH_SIZE],
    ).fetchall()

    if not units:
        print("✔ No units left for C-v1.1 review")
        return

    reviews = []

    for unit_id, content in units:
        content_obj = json.loads(content)
        text = content_obj.get("text", "")

        result = run_critic(text)

        reviews.append((
            str(uuid4()),
            unit_id,
            result.get("decision", "revise"),
            None,  # quality (unused here)
            None,  # clarity
            None,  # engineering_value
            None,  # redundancy
            f"c11:{json.dumps(result, ensure_ascii=False)}",
            datetime.now(UTC),
        ))

        print(f"[C-v1.1] {str(unit_id)[:8]} → {result.get('decision')}")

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

    print(f"✔ C-v1.1 reviewed {len(reviews)} teaching units")

# =======================

if __name__ == "__main__":
    main()
