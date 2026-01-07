from __future__ import annotations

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
