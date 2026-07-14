from __future__ import annotations

import os
import sys
from typing import Optional


ANSI_RESET = "\033[0m"
ANSI_BOLD = "\033[1m"
ANSI_DIM = "\033[2m"
ANSI_PURPLE = "\033[95m"
ANSI_GREEN = "\033[92m"
ANSI_BLUE = "\033[94m"


def _use_color() -> bool:
    if os.environ.get("CHAPPIE_NO_COLOR") == "1":
        return False
    return sys.stdout.isatty()


def style(text: str, *, color: Optional[str] = None, bold: bool = False, dim: bool = False) -> str:
    if not _use_color():
        return text
    parts = []
    if bold:
        parts.append(ANSI_BOLD)
    if dim:
        parts.append(ANSI_DIM)
    if color:
        parts.append(color)
    if not parts:
        return text
    return "".join(parts) + text + ANSI_RESET


def spinner_frame(index: int) -> str:
    frames = ["|", "/", "-", "\\"]
    return frames[index % len(frames)]


def format_progress_bar(
    *,
    current: int,
    total: Optional[int],
    width: int = 26,
    fill: str = "=",
    empty: str = "-",
) -> str:
    if total and total > 0:
        ratio = max(0.0, min(1.0, current / float(total)))
        percent = int(round(ratio * 100))
    else:
        ratio = 0.0
        percent = 0
    filled = int(round(width * ratio))
    bar = fill * filled + empty * (width - filled)
    label = f"{percent}%"
    if width >= len(label) + 2:
        start = max(1, (width - len(label)) // 2)
        bar = bar[:start] + label + bar[start + len(label) :]
    if _use_color():
        bar = style(bar, color=ANSI_GREEN)
    return f"[{bar}]"


def xp_title(text: str) -> str:
    return style(text, color=ANSI_PURPLE, bold=True)


def xbox_title(text: str) -> str:
    return style(text, color=ANSI_GREEN, bold=True)
