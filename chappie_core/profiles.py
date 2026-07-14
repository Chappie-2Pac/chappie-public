from __future__ import annotations

import os
from typing import Dict

from chappie_core.config import ChappieConfig


PROFILE_DESCRIPTIONS: Dict[str, str] = {
    "jetson-orin-nano": "Inference-optimierte Defaults fuer Jetson Orin Nano (llama.cpp/GGUF).",
}


def list_profiles() -> list[str]:
    return sorted(PROFILE_DESCRIPTIONS.keys())


def apply_profile(config: ChappieConfig, profile: str) -> ChappieConfig:
    name = profile.lower().strip()
    if name in {"jetson", "orin", "orin-nano", "jetson-orin-nano"}:
        threads = os.cpu_count() or 4
        llm_update = {
            "provider": "llama_cpp",
            "context_length": 2048,
            "gpu_layers": 20,
            "threads": max(2, threads - 2),
            "max_new_tokens": 256,
            "temperature": 0.2,
            "device": "cuda",
        }
        return config.model_copy(update={"llm": config.llm.model_copy(update=llm_update)})

    raise ValueError(f"Unknown profile: {profile}")
