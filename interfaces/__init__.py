"""
Interfaces define all external interaction boundaries of Chappie.

Core logic MUST NOT directly depend on concrete implementations.
All I/O, models, audio, and user interaction happens through these interfaces.
"""

from .llm_interface import LLMInterface
from .llm_factory import build_llm
from .stt_interface import STTInterface
from .tts_interface import TTSInterface
from .tts_factory import build_tts
from .transformers_llm import TransformersLLM, Magistral7BLLM
from .llama_cpp_llm import LlamaCppLLM

__all__ = [
    "LLMInterface",
    "build_llm",
    "TransformersLLM",
    "Magistral7BLLM",
    "LlamaCppLLM",
    "STTInterface",
    "TTSInterface",
    "build_tts",
    "CLIInterface",
]


def __getattr__(name: str):
    if name == "CLIInterface":
        from .cli import CLIInterface

        return CLIInterface
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
