#!/usr/bin/env python3
"""
teaching_unit_generator_c2.py

C-v2 Generator:
Repairs teaching units using structured critic feedback.
"""

import json
import os
from pathlib import Path
from typing import Any, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = os.environ.get("CHAPPIE_C2_MODEL_DIR", "").strip()
MAX_NEW_TOKENS = 500
_LOADED: Optional[Tuple[Any, Any]] = None

SYSTEM_PROMPT = """
You are an expert technical editor.

Task:
Revise the teaching unit using the provided critique.

Rules:
- Fix weaknesses explicitly
- Preserve factual correctness
- Increase epistemic density
- Remove fluff, intros, summaries
- Output ONLY revised teaching unit text
"""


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
        "No C-v2 model directory found; set CHAPPIE_C2_MODEL_DIR to a local model."
    )


def _load_model(model_dir: Optional[str] = None) -> Tuple[Any, Any]:
    global _LOADED
    if _LOADED is not None and model_dir is None:
        return _LOADED
    try:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except Exception as exc:  # pragma: no cover - optional path
        raise RuntimeError("C-v2 requires the optional Transformers/Torch dependencies.") from exc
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

def build_prompt(unit_text: str, critique: dict) -> str:
    return f"""<s>[INST]
{SYSTEM_PROMPT}

Original Teaching Unit:
{unit_text}

Critique:
{json.dumps(critique, ensure_ascii=False, indent=2)}
[/INST]
"""

def repair_unit(
    unit_text: str,
    critique: dict,
    *,
    model_dir: Optional[str] = None,
    max_new_tokens: Optional[int] = None,
) -> str:
    if not isinstance(unit_text, str) or not unit_text.strip():
        raise ValueError("unit_text must be a non-empty string")
    tokenizer, model = _load_model(model_dir=model_dir)
    import torch

    prompt = build_prompt(unit_text, critique)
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
    result = decoded.strip()
    if not result:
        raise RuntimeError("C-v2 model returned an empty repair")
    return result
