#!/usr/bin/env python3
"""
Bootstrap Chappie: install system deps, create venv, install pip deps.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VENV = ROOT / ".venv"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bootstrap Chappie environment.")
    parser.add_argument(
        "--venv",
        default=str(DEFAULT_VENV),
        help="Virtualenv path (default: .venv)",
    )
    parser.add_argument(
        "--skip-system",
        action="store_true",
        help="Skip system dependency installation",
    )
    parser.add_argument(
        "--skip-pip",
        action="store_true",
        help="Skip pip dependency installation",
    )
    parser.add_argument(
        "--skip-update",
        action="store_true",
        help="Skip apt update in system installer",
    )
    parser.add_argument(
        "--no-sudo",
        action="store_true",
        help="Do not use sudo for system installs",
    )
    parser.add_argument(
        "--pip-args",
        default="",
        help="Extra args for pip install (quoted)",
    )
    return parser.parse_args()


def _run(cmd: list[str], *, cwd: Path) -> int:
    print(">> " + " ".join(cmd))
    return subprocess.run(cmd, cwd=str(cwd), check=False).returncode


def _venv_python(path: Path) -> Path:
    if os.name == "nt":
        return path / "Scripts" / "python.exe"
    return path / "bin" / "python"


def main() -> int:
    args = parse_args()
    if not args.skip_system:
        cmd = [sys.executable, str(ROOT / "scripts" / "install_system_deps.py")]
        if args.skip_update:
            cmd.append("--skip-update")
        if args.no_sudo:
            cmd.append("--no-sudo")
        rc = _run(cmd, cwd=ROOT)
        if rc != 0:
            return rc

    if args.skip_pip:
        return 0

    venv_path = Path(args.venv).expanduser()
    if not venv_path.exists():
        rc = _run([sys.executable, "-m", "venv", str(venv_path)], cwd=ROOT)
        if rc != 0:
            return rc

    venv_python = _venv_python(venv_path)
    if not venv_python.exists():
        sys.stderr.write(f"Venv python not found: {venv_python}\n")
        return 1

    rc = _run([str(venv_python), "-m", "pip", "install", "--upgrade", "pip"], cwd=ROOT)
    if rc != 0:
        return rc

    pip_args = args.pip_args.split() if args.pip_args else []
    rc = _run(
        [str(venv_python), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")]
        + pip_args,
        cwd=ROOT,
    )
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
