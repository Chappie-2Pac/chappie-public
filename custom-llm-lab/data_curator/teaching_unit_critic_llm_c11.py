#!/usr/bin/env python3
"""
teaching_unit_critic_llm_c11.py

C-v1.1:
LLM-based explanatory critic for Teaching Units
"""

import json
import os
from pathlib import Path
from typing import Any, Optional, Tuple
from uuid import uuid4
from datetime import datetime, timezone

# =======================
# CONFIG
# =======================

DB_PATH = "data_curator.db"
REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = os.environ.get("CHAPPIE_C11_MODEL_DIR", "").strip()
BATCH_SIZE = 25
MAX_NEW_TOKENS = 400
_LOADED: Optional[Tuple[Any, Any]] = None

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

def _resolve_model_dir(model_dir: Optional[str] = None) -> Path:
    configured = (model_dir or MODEL_DIR).strip()
    candidates = []
    if configured:
        candidates.append(Path(configured).expanduser())
    candidates.extend(
        [
            REPO_ROOT / "storage" / "models" / "mistralai__Mistral-7B-Instruct-v0.3",
            Path("mistral-7b-custom"),
        ]
    )
    for candidate in candidates:
        path = candidate if candidate.is_absolute() else (REPO_ROOT / candidate).resolve()
        if path.is_dir():
            return path
    raise FileNotFoundError(
        "No C-v1.1 model directory found; set CHAPPIE_C11_MODEL_DIR to a local model."
    )


def _load_model(model_dir: Optional[str] = None) -> Tuple[Any, Any]:
    global _LOADED
    if _LOADED is not None and model_dir is None:
        return _LOADED
    try:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except Exception as exc:  # pragma: no cover - optional path
        raise RuntimeError("C-v1.1 requires the optional Transformers/Torch dependencies.") from exc
    resolved = _resolve_model_dir(model_dir)
    tokenizer = AutoTokenizer.from_pretrained(resolved, use_fast=True)
    kwargs = {"torch_dtype": torch.float16 if torch.cuda.is_available() else torch.float32}
    if torch.cuda.is_available():
        kwargs["device_map"] = "auto"
    model = AutoModelForCausalLM.from_pretrained(resolved, **kwargs)
    model.eval()
    if model_dir is None:
        _LOADED = (tokenizer, model)
    return tokenizer, model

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

def run_critic(
    text: str,
    *,
    model_dir: Optional[str] = None,
    max_new_tokens: Optional[int] = None,
) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("critic text must be a non-empty string")
    tokenizer, model = _load_model(model_dir=model_dir)
    import torch

    prompt = build_prompt(text)

    inputs = tokenizer(prompt, return_tensors="pt")
    inputs = {key: value.to(model.device) for key, value in inputs.items()}

    with torch.inference_mode():
        output = model.generate(
            **inputs,
            max_new_tokens=max(1, int(max_new_tokens or MAX_NEW_TOKENS)),
            do_sample=False,
            pad_token_id=getattr(tokenizer, "pad_token_id", None)
            or getattr(tokenizer, "eos_token_id", None),
        )

    prompt_length = inputs["input_ids"].shape[-1]
    decoded = tokenizer.decode(output[0][prompt_length:], skip_special_tokens=True)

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
    import duckdb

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
            datetime.now(timezone.utc),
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
