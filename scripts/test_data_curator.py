#!/usr/bin/env python3
"""
Offline-friendly test suite for custom-llm-lab/data_curator.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import py_compile
import sys
from pathlib import Path
from typing import Iterable, List, Optional


ROOT = Path(__file__).resolve().parents[1]

DEFAULT_SKIP_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "unsloth_compiled_cache",
}


def _resolve_root(raw: Optional[str]) -> Path:
    if raw:
        path = Path(raw).expanduser()
        if path.is_dir():
            return path
        raise FileNotFoundError(path)
    local = ROOT / "custom-llm-lab" / "data_curator"
    if local.exists():
        return local
    fallback = Path.home() / "Downloads" / "custom-llm-lab" / "data_curator"
    if fallback.exists():
        return fallback
    raise FileNotFoundError("custom-llm-lab/data_curator not found.")


def _iter_py_files(root: Path, *, skip_dirs: set[str]) -> Iterable[Path]:
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for name in files:
            if name.endswith(".py"):
                yield Path(base) / name


def _match_any(path: Path, patterns: List[str]) -> bool:
    if not patterns:
        return True
    for pattern in patterns:
        if fnmatch.fnmatch(path.name, pattern) or fnmatch.fnmatch(str(path), pattern):
            return True
    return False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Offline tests for data_curator")
    parser.add_argument("--root", help="Path to data_curator (defaults to local/Downloads)")
    parser.add_argument(
        "--include",
        action="append",
        help="Glob pattern to include (repeatable, default: all)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        help="Glob pattern to exclude (repeatable)",
    )
    parser.add_argument(
        "--skip-dir",
        action="append",
        help="Directory name to skip (repeatable)",
    )
    parser.add_argument("--limit", type=int, help="Limit number of files")
    parser.add_argument("--report", help="Write JSON report")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = _resolve_root(args.root)
    skip_dirs = set(DEFAULT_SKIP_DIRS)
    if args.skip_dir:
        skip_dirs.update({item.strip() for item in args.skip_dir if item.strip()})
    include = [item for item in (args.include or []) if item]
    exclude = [item for item in (args.exclude or []) if item]

    files = []
    for path in _iter_py_files(root, skip_dirs=skip_dirs):
        if include and not _match_any(path, include):
            continue
        if exclude and _match_any(path, exclude):
            continue
        files.append(path)

    if args.limit:
        files = files[: max(0, args.limit)]

    failures = []
    for path in files:
        try:
            py_compile.compile(str(path), doraise=True)
        except py_compile.PyCompileError as exc:
            failures.append({"path": str(path), "error": str(exc)})
        except Exception as exc:
            failures.append({"path": str(path), "error": str(exc)})

    report = {
        "root": str(root),
        "total": len(files),
        "failed": len(failures),
        "passed": len(files) - len(failures),
        "failures": failures,
    }

    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        "[DataCurator] total={total} passed={passed} failed={failed}".format(**report)
    )
    if failures:
        for item in failures[:10]:
            print(f"[DataCurator] FAIL {item['path']} :: {item['error']}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
