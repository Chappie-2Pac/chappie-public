"""Resolve project-local command line tools consistently.

Chappie is commonly started through a virtual environment, but the launcher is
also documented as a direct ``python3`` invocation. Looking only at ``PATH``
made those supported entry paths disagree about optional tools such as
``llama-cli``. This module keeps the local resolution order explicit.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Iterable, Optional


ROOT = Path(__file__).resolve().parents[1]


def _is_executable(path: Path) -> bool:
    try:
        return path.is_file() and os.access(path, os.X_OK)
    except OSError:
        return False


def candidate_tool_paths(tool: str) -> Iterable[Path]:
    """Yield deterministic local candidates for a command name or path."""

    raw = str(tool or "").strip()
    if not raw:
        return
    requested = Path(raw).expanduser()
    if requested.is_absolute() or requested.parent != Path("."):
        yield requested
        return

    name = requested.name
    seen: set[Path] = set()
    configured_home = os.environ.get("CARGO_HOME", "").strip()
    interpreter_path = Path(sys.executable)
    candidates = [
        Path(configured_home).expanduser() / "bin" / name if configured_home else None,
        ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin") / name,
        interpreter_path.parent / name,
        interpreter_path.resolve().parent / name,
        Path.home() / ".cargo" / "bin" / name,
    ]
    for candidate in candidates:
        if candidate is None:
            continue
        resolved = candidate.resolve(strict=False)
        if resolved in seen:
            continue
        seen.add(resolved)
        yield candidate


def resolve_tool(tool: str) -> Optional[str]:
    """Return an executable path for *tool*, or ``None`` if unavailable."""

    for candidate in candidate_tool_paths(tool):
        if _is_executable(candidate):
            return str(candidate)
    return shutil.which(str(tool or "").strip())


def tool_available(tool: str) -> bool:
    return resolve_tool(tool) is not None


def rust_target_dir(crate_dir: Path) -> Path:
    """Return the Cargo target directory for a crate.

    Cargo accepts ``CARGO_TARGET_DIR`` as either an absolute path or a path
    relative to the directory from which Cargo is invoked.  Keeping this
    resolution in one place prevents bootstrap, pipeline, and diagnostics
    from disagreeing about where a release binary was written.
    """

    configured = os.environ.get("CARGO_TARGET_DIR", "").strip()
    if not configured:
        return crate_dir / "target"
    target = Path(configured).expanduser()
    if target.is_absolute():
        return target
    return (crate_dir / target).resolve()


def rust_engine_path(crate_dir: Path, binary_name: str) -> Path:
    """Return the release binary path produced by Cargo for *crate_dir*."""

    return rust_target_dir(crate_dir) / "release" / binary_name
