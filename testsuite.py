#!/usr/bin/env python3
"""
Lightweight test runner for the Chappie workspace.
Defaults to pytest over tests/ unless extra args are provided.
"""

from __future__ import annotations

import subprocess
import sys


def main() -> int:
    cmd = [sys.executable, "-m", "pytest"]
    args = sys.argv[1:]
    if not any(arg and not arg.startswith("-") for arg in args):
        args.append("tests")
    cmd.extend(args)
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
