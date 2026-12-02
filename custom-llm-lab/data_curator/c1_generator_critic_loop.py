#!/usr/bin/env python3
"""Small, explicit C-v1 generator adapter.

This file is a historical experimental path and is not part of Chappie's
deterministic default pipeline. The old version loaded a non-existent
``mistral-7b-custom`` directory during import and did not define the
``generate`` function consumed by its smoke test. Model loading is therefore
lazy and configurable so importing the module remains safe, while an actual
run fails with a useful dependency/model message.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional, Tuple


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_CANDIDATES = (
    REPO_ROOT / "storage" / "models" / "mistralai__Mistral-7B-Instruct-v0.3",
    Path("mistral-7b-custom"),
)
MODEL_DIR = os.environ.get("CHAPPIE_C1_MODEL_DIR", "").strip()
LORA_PATH = os.environ.get("CHAPPIE_C1_LORA_PATH", "").strip()
try:
    MAX_NEW_TOKENS = max(1, int(os.environ.get("CHAPPIE_C1_MAX_NEW_TOKENS", "256") or "256"))
except ValueError:
    MAX_NEW_TOKENS = 256

_LOADED: Optional[Tuple[Any, Any]] = None


def _resolve_model_dir(model_dir: Optional[str] = None) -> Path:
    configured = (model_dir or MODEL_DIR).strip()
    if configured:
        path = Path(configured).expanduser()
        if not path.is_absolute():
            path = (REPO_ROOT / path).resolve()
        if path.is_dir():
            return path
        raise FileNotFoundError(f"C-v1 model directory does not exist: {path}")
    for candidate in DEFAULT_MODEL_CANDIDATES:
        path = candidate.expanduser()
        if not path.is_absolute():
            path = (REPO_ROOT / path).resolve()
        if path.is_dir():
            return path
    tried = ", ".join(str(path) for path in DEFAULT_MODEL_CANDIDATES)
    raise FileNotFoundError(
        "No C-v1 model directory found. Set CHAPPIE_C1_MODEL_DIR to a local "
        f"Transformers model directory (tried: {tried})."
    )


def _resolve_lora_path(lora_path: Optional[str] = None) -> Optional[Path]:
    configured = (lora_path or LORA_PATH).strip()
    if not configured:
        return None
    path = Path(configured).expanduser()
    if not path.is_absolute():
        path = (REPO_ROOT / path).resolve()
    if not path.is_dir():
        raise FileNotFoundError(f"C-v1 LoRA directory does not exist: {path}")
    return path


def _load_model(model_dir: Optional[str] = None, lora_path: Optional[str] = None) -> Tuple[Any, Any]:
    """Load tokenizer/model once, with CPU-safe dtype and optional LoRA."""
    global _LOADED
    if _LOADED is not None and model_dir is None and lora_path is None:
        return _LOADED
    try:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except Exception as exc:  # pragma: no cover - depends on optional extra
        raise RuntimeError(
            "C-v1 requires the optional Transformers/Torch dependencies; "
            "install the [llm] extra in the active venv."
        ) from exc

    resolved_model = _resolve_model_dir(model_dir)
    tokenizer = AutoTokenizer.from_pretrained(resolved_model, use_fast=True)
    load_kwargs: dict[str, Any] = {
        "torch_dtype": torch.float16 if torch.cuda.is_available() else torch.float32,
    }
    if torch.cuda.is_available():
        load_kwargs["device_map"] = "auto"
    model = AutoModelForCausalLM.from_pretrained(resolved_model, **load_kwargs)

    resolved_lora = _resolve_lora_path(lora_path)
    if resolved_lora is not None:
        try:
            from peft import PeftModel
        except Exception as exc:  # pragma: no cover - optional extra
            raise RuntimeError(
                "CHAPPIE_C1_LORA_PATH was set, but PEFT is unavailable; "
                "install the [training] extra."
            ) from exc
        model = PeftModel.from_pretrained(model, resolved_lora)

    model.eval()
    if model_dir is None and lora_path is None:
        _LOADED = (tokenizer, model)
    return tokenizer, model


def _format_prompt(tokenizer: Any, prompt: str) -> str:
    messages = [{"role": "user", "content": prompt}]
    apply_chat_template = getattr(tokenizer, "apply_chat_template", None)
    if callable(apply_chat_template):
        try:
            return apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        except Exception:
            pass
    return prompt


def generate(
    prompt: str,
    *,
    model_dir: Optional[str] = None,
    lora_path: Optional[str] = None,
    max_new_tokens: Optional[int] = None,
) -> str:
    """Generate one response using the configured local C-v1 model."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("C-v1 prompt must be a non-empty string")
    tokenizer, model = _load_model(model_dir=model_dir, lora_path=lora_path)
    import torch

    formatted = _format_prompt(tokenizer, prompt)
    inputs = tokenizer(formatted, return_tensors="pt")
    try:
        device = model.device
    except Exception:
        device = next(model.parameters()).device
    inputs = {key: value.to(device) for key, value in inputs.items()}
    token_limit = max(1, int(max_new_tokens or MAX_NEW_TOKENS))
    with torch.inference_mode():
        output = model.generate(
            **inputs,
            max_new_tokens=token_limit,
            do_sample=False,
            pad_token_id=getattr(tokenizer, "pad_token_id", None)
            or getattr(tokenizer, "eos_token_id", None),
        )
    prompt_length = inputs["input_ids"].shape[-1]
    generated = output[0][prompt_length:]
    text = tokenizer.decode(generated, skip_special_tokens=True).strip()
    if not text:
        raise RuntimeError("C-v1 model returned an empty response")
    return text


__all__ = ["generate"]
