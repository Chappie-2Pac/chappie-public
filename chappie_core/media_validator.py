from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Sequence, List, Tuple

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi"}


def _normalize_paths(values: Sequence[str]) -> List[Path]:
    normalized: List[Path] = []
    seen: set[str] = set()
    for raw in values:
        if not raw:
            continue
        path = Path(raw.strip()).expanduser()
        if not path or str(path) in seen:
            continue
        seen.add(str(path))
        normalized.append(path)
    return normalized


def _ensure_ffprobe_available(binary: str) -> None:
    try:
        subprocess.run([binary, "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    except FileNotFoundError as exc:
        raise RuntimeError(f"ffprobe binary not found: {binary}") from exc
    except subprocess.CalledProcessError:
        # even if ffprobe returns non-zero, we only care that it exists
        return


def build_media_denylist(
    *,
    allowlist_file: Path,
    output_path: Path,
    ffprobe_binary: str = "ffprobe",
    timeout_seconds: float = 20.0,
) -> List[Tuple[str, str]]:
    """
    Validate the files listed in *allowlist_file* and write any failing entries
    to *output_path*. Returns a list of tuples (path, reason) for each invalid file.
    """
    if not allowlist_file.exists():
        raise FileNotFoundError(f"Allowlist missing: {allowlist_file}")
    _ensure_ffprobe_available(ffprobe_binary)

    lines = [line.strip() for line in allowlist_file.read_text(encoding="utf-8", errors="ignore").splitlines()]
    if not lines:
        return []

    candidates = _normalize_paths(lines)
    invalid: List[Tuple[str, str]] = []
    for candidate in candidates:
        if not candidate.exists():
            invalid.append((str(candidate), "missing"))
            continue
        if candidate.suffix.lower() not in VIDEO_EXTENSIONS:
            continue
        cmd = [
            ffprobe_binary,
            "-v",
            "error",
            "-select_streams",
            "v",
            "-show_entries",
            "stream=index",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(candidate),
        ]
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout_seconds, check=True)
        except subprocess.TimeoutExpired:
            invalid.append((str(candidate), "timeout"))
        except subprocess.CalledProcessError:
            invalid.append((str(candidate), "ffprobe-error"))
        except FileNotFoundError as exc:
            raise RuntimeError(f"ffprobe binary not found: {ffprobe_binary}") from exc

    if invalid:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as handle:
            for path_str, _reason in invalid:
                handle.write(path_str + "\n")

    return invalid
