# fast_rules.py
from pathlib import Path

# harte Ausschlüsse – KEINE Diskussion
BLOCK_EXTENSIONS = {
    ".exe", ".msi", ".rpm", ".deb", ".appimage",
    ".iso", ".img",
    ".zip", ".7z", ".rar", ".tar", ".gz",
    ".bin", ".dll", ".so",
}

BLOCK_KEYWORDS = {
    # installer / binaries
    "installer", "setup", "install",
    # games / entertainment
    "jackass", "episode", "season", "s01", "s02",
    # torrents / piracy tools
    "utorrent", "bittorrent",
}

ALLOW_EXTENSIONS = {
    ".pdf", ".txt", ".md",
    ".py", ".c", ".cpp", ".rs", ".go", ".java",
    ".ipynb",
    ".mp4", ".mkv", ".avi",  # videos are allowed → transcribed later
}

def fast_rule_decision(entry):
    name = entry.get("name", "").lower()
    ext = entry.get("extension", "").lower()

    # 1. harte Block-Extensions
    if ext in BLOCK_EXTENSIONS:
        return "BLOCK", f"Binary / installer / archive ({ext})"

    # 2. offensichtliche Keywords
    for kw in BLOCK_KEYWORDS:
        if kw in name:
            return "BLOCK", f"Blocked keyword: {kw}"

    # 3. bekannte erlaubte Text-/Code-/Videoformate
    if ext in ALLOW_EXTENSIONS:
        return None, None  # LLM entscheiden lassen

    # 4. alles andere → REVIEW durch LLM
    return None, None
