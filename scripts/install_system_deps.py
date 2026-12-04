#!/usr/bin/env python3
"""
Install system packages needed for Chappie.
Supports apt, dnf, pacman, zypper, and brew.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]

SYSTEM_PACKAGES: Dict[str, List[str]] = {
    "apt": [
        "tmux",
        "ffmpeg",
        "cargo",
        "rustc",
        "python3-venv",
        "tesseract-ocr",
        "tesseract-ocr-eng",
        "ocrmypdf",
        "poppler-utils",
        "python3-tk",
        "ghostscript",
        "qpdf",
    ],
    "dnf": [
        "tmux",
        "ffmpeg",
        "cargo",
        "rust",
        "tesseract",
        "tesseract-langpack-eng",
        "ocrmypdf",
        "poppler-utils",
        "python3-tkinter",
        "ghostscript",
        "qpdf",
    ],
    "pacman": [
        "tmux",
        "ffmpeg",
        "rust",
        "tesseract",
        "tesseract-data-eng",
        "ocrmypdf",
        "poppler",
        "tk",
        "ghostscript",
        "qpdf",
    ],
    "zypper": [
        "tmux",
        "ffmpeg",
        "cargo",
        "rust",
        "tesseract-ocr",
        "tesseract-ocr-traineddata-english",
        "ocrmypdf",
        "poppler-tools",
        "python3-tk",
        "ghostscript",
        "qpdf",
    ],
    "brew": [
        "tmux",
        "ffmpeg",
        "rust",
        "tesseract",
        "ocrmypdf",
        "poppler",
        "tcl-tk",
        "ghostscript",
        "qpdf",
    ],
}

MANAGER_ALIASES = {
    "apt-get": "apt",
    "dnf": "dnf",
    "pacman": "pacman",
    "zypper": "zypper",
    "brew": "brew",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Install Chappie system dependencies.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the commands without executing them",
    )
    parser.add_argument(
        "--no-sudo",
        action="store_true",
        help="Do not use sudo even if not root",
    )
    parser.add_argument(
        "--skip-update",
        action="store_true",
        help="Skip apt update step",
    )
    parser.add_argument(
        "--manager",
        choices=sorted(SYSTEM_PACKAGES.keys()),
        help="Override package manager detection",
    )
    return parser.parse_args()


def _read_os_release() -> Dict[str, str]:
    path = Path("/etc/os-release")
    if not path.exists():
        return {}
    data = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key] = value.strip().strip('"')
    return data


def _detect_manager() -> Optional[str]:
    if sys.platform == "darwin":
        return "brew"
    if os.name != "posix":
        return None
    os_release = _read_os_release()
    tokens = set()
    for value in (os_release.get("ID", ""), os_release.get("ID_LIKE", "")):
        tokens.update(value.split())
    if tokens & {"arch", "cachyos", "manjaro", "endeavouros"}:
        return "pacman"
    if tokens & {"debian", "ubuntu"}:
        return "apt"
    if tokens & {"fedora", "rhel", "centos"}:
        return "dnf"
    if tokens & {"suse", "opensuse"}:
        return "zypper"
    for binary, alias in MANAGER_ALIASES.items():
        if shutil.which(binary):
            return alias
    return None


def _needs_sudo(no_sudo: bool) -> bool:
    if no_sudo:
        return False
    if hasattr(os, "geteuid"):
        return os.geteuid() != 0
    return True


def _build_commands(
    manager: str, packages: List[str], *, use_sudo: bool, skip_update: bool
) -> List[List[str]]:
    cmds: List[List[str]] = []
    prefix: List[str] = ["sudo"] if use_sudo else []
    if manager == "apt":
        if not skip_update:
            cmds.append(prefix + ["apt-get", "update"])
        cmds.append(prefix + ["apt-get", "install", "-y"] + packages)
        return cmds
    if manager == "dnf":
        cmds.append(prefix + ["dnf", "install", "-y"] + packages)
        return cmds
    if manager == "pacman":
        cmds.append(prefix + ["pacman", "-S", "--needed", "--noconfirm"] + packages)
        return cmds
    if manager == "zypper":
        cmds.append(prefix + ["zypper", "--non-interactive", "install"] + packages)
        return cmds
    if manager == "brew":
        cmds.append(["brew", "install"] + packages)
        return cmds
    return cmds


def _run_commands(cmds: List[List[str]], dry_run: bool) -> int:
    for cmd in cmds:
        printable = " ".join(cmd)
        print(f">> {printable}")
        if dry_run:
            continue
        result = subprocess.run(cmd, check=False)
        if result.returncode != 0:
            return result.returncode
    return 0


def main() -> int:
    args = parse_args()
    manager = args.manager or _detect_manager()
    if not manager:
        sys.stderr.write("Unsupported OS or package manager.\n")
        sys.stderr.write("Please install system deps manually.\n")
        return 1
    packages = SYSTEM_PACKAGES.get(manager, [])
    if not packages:
        sys.stderr.write(f"No package list for manager: {manager}\n")
        return 1
    use_sudo = _needs_sudo(args.no_sudo)
    cmds = _build_commands(
        manager, packages, use_sudo=use_sudo, skip_update=args.skip_update
    )
    if not cmds:
        sys.stderr.write("No install commands generated.\n")
        return 1
    return _run_commands(cmds, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
