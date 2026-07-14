from __future__ import annotations

import inspect
from typing import Optional


def looks_like_garbage_transcript(text: Optional[str]) -> bool:
    """
    Return True when a transcript is suspiciously uniform or non-alphanumeric.
    """
    if not text:
        return False
    stripped = "".join(ch for ch in text if not ch.isspace())
    if len(stripped) < 40:
        return False
    unique = {ch for ch in stripped}
    if len(unique) == 1:
        return True
    alnum = sum(1 for ch in stripped if ch.isalnum())
    if alnum / max(1, len(stripped)) < 0.1:
        return True
    return False


_FASTER_WHISPER_BATCH_SIZE_SUPPORT: Optional[bool] = None


def faster_whisper_supports_batch_size() -> bool:
    global _FASTER_WHISPER_BATCH_SIZE_SUPPORT
    if _FASTER_WHISPER_BATCH_SIZE_SUPPORT is not None:
        return _FASTER_WHISPER_BATCH_SIZE_SUPPORT
    try:
        from faster_whisper import WhisperModel
    except Exception:
        _FASTER_WHISPER_BATCH_SIZE_SUPPORT = False
        return False
    try:
        signature = inspect.signature(WhisperModel.transcribe)
        params = signature.parameters
        supports_kwargs = any(
            param.kind == inspect.Parameter.VAR_KEYWORD for param in params.values()
        )
        _FASTER_WHISPER_BATCH_SIZE_SUPPORT = "batch_size" in params or supports_kwargs
        return _FASTER_WHISPER_BATCH_SIZE_SUPPORT
    except (TypeError, ValueError):
        _FASTER_WHISPER_BATCH_SIZE_SUPPORT = True
        return True
