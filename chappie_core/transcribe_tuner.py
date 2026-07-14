"""Heuristics for maximizing faster-whisper throughput."""
from __future__ import annotations

from typing import Dict, Optional


def detect_gpu_memory_gb(*, device: str = "cuda") -> Optional[float]:
    """Return the CUDA device memory in GiB if a GPU is available."""
    if device == "cpu":
        return None
    try:
        import torch
    except ImportError:
        return None
    if device == "cuda" or device == "auto":
        if not torch.cuda.is_available():
            return None
    else:
        return None

    try:
        props = torch.cuda.get_device_properties(0)
        return props.total_memory / 1024**3
    except (RuntimeError, OSError):
        return None


def recommend_faster_whisper_settings(
    *,
    gpu_memory_gb: Optional[float],
    current_batch_size: int,
    current_beam_size: int,
    current_cpu_threads: int,
    current_compute_type: str,
    supports_batch_size: bool = True,
) -> Dict[str, object]:
    """Return throughput-minded overrides for faster-whisper settings."""
    profile = _select_profile(gpu_memory_gb)
    tuned: Dict[str, object] = {}

    if supports_batch_size and profile["batch_size"] > current_batch_size:
        tuned["batch_size"] = profile["batch_size"]
    if profile["beam_size"] > current_beam_size:
        tuned["beam_size"] = profile["beam_size"]

    current_type = (current_compute_type or "").strip().lower()
    if current_type in {"", "auto"}:
        current_rank = _compute_rank(current_compute_type)
        recommended_rank = _compute_rank(profile["compute_type"])
        if recommended_rank > current_rank:
            tuned["compute_type"] = profile["compute_type"]

    if profile["cpu_threads"] > current_cpu_threads:
        tuned["cpu_threads"] = profile["cpu_threads"]

    return tuned


def _select_profile(gpu_memory_gb: Optional[float]) -> Dict[str, object]:
    if gpu_memory_gb is None:
        return {
            "batch_size": 4,
            "beam_size": 4,
            "compute_type": "float32",
            "cpu_threads": 0,
        }
    if gpu_memory_gb >= 12:
        return {
            "batch_size": 8,
            "beam_size": 6,
            "compute_type": "int8_float16",
            "cpu_threads": 0,
        }
    if gpu_memory_gb >= 8:
        return {
            "batch_size": 6,
            "beam_size": 6,
            "compute_type": "float16",
            "cpu_threads": 0,
        }
    if gpu_memory_gb >= 6:
        return {
            "batch_size": 5,
            "beam_size": 5,
            "compute_type": "float16",
            "cpu_threads": 0,
        }
    if gpu_memory_gb >= 4:
        return {
            "batch_size": 4,
            "beam_size": 4,
            "compute_type": "float16",
            "cpu_threads": 0,
        }
    return {
        "batch_size": 3,
        "beam_size": 3,
        "compute_type": "float32",
        "cpu_threads": 4,
    }


def _compute_rank(value: str) -> int:
    lookup = {
        "int8_float16": 3,
        "float16": 2,
        "float32": 1,
    }
    return lookup.get((value or "").strip().lower(), 0)
