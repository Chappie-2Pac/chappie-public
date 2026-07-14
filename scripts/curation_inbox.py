#!/usr/bin/env python3
"""
Stage files into a curation inbox directory with allow/deny filters.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
from pathlib import Path
from typing import Iterable, List, Optional


SKIP_DIR_NAMES = {
    ".git",
    ".cache",
    "__pycache__",
    ".venv",
    "node_modules",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stage files into a curation inbox")
    parser.add_argument(
        "--source",
        action="append",
        help="Source file or directory (repeatable)",
    )
    parser.add_argument(
        "--inbox",
        default="storage/inbox",
        help="Inbox directory (default: storage/inbox)",
    )
    parser.add_argument(
        "--mode",
        choices=["copy", "move", "symlink"],
        default="copy",
        help="How to stage files (default: copy)",
    )
    parser.add_argument(
        "--allow",
        action="append",
        help="Allowlist pattern (repeatable)",
    )
    parser.add_argument(
        "--deny",
        action="append",
        help="Denylist pattern (repeatable)",
    )
    parser.add_argument(
        "--allow-file",
        help="Path to allowlist patterns file",
    )
    parser.add_argument(
        "--deny-file",
        help="Path to denylist patterns file",
    )
    parser.add_argument(
        "--skip-list",
        help="Path to newline-delimited source paths to skip",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        help="Stop after staging this many files",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        help="Stop after staging this many bytes",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be staged without copying",
    )
    return parser.parse_args()


def iter_files(sources: Iterable[Path]) -> Iterable[Path]:
    for source in sources:
        if source.is_file():
            yield source
            continue
        if not source.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(source):
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIR_NAMES]
            for name in filenames:
                yield Path(dirpath) / name


def load_patterns(paths: Optional[str], inline: Optional[List[str]]) -> List[str]:
    patterns: List[str] = []
    if inline:
        patterns.extend([p.strip() for p in inline if p and p.strip()])
    if paths:
        path = Path(paths)
        if path.exists():
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                patterns.append(line)
    return patterns


def load_skip_list(path: Optional[str]) -> set[str]:
    if not path:
        return set()
    file_path = Path(path)
    if not file_path.exists():
        return set()
    skip = set()
    for line in file_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        if raw.startswith("{"):
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = None
            if isinstance(payload, dict):
                source = payload.get("source") or payload.get("path")
                if source:
                    skip.add(str(Path(source).resolve()))
                    continue
        skip.add(str(Path(raw).resolve()))
    return skip


def matches(path: Path, patterns: List[str]) -> bool:
    for pattern in patterns:
        if fnmatch.fnmatch(str(path), pattern) or fnmatch.fnmatch(path.name, pattern):
            return True
    return False


def unique_dest(dest_dir: Path, name: str) -> Path:
    candidate = dest_dir / name
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    for idx in range(1, 1000):
        next_name = f"{stem}_{idx}{suffix}"
        candidate = dest_dir / next_name
        if not candidate.exists():
            return candidate
    raise RuntimeError("Unable to create unique filename after 1000 attempts.")


def stage_file(src: Path, dest_dir: Path, mode: str, dry_run: bool) -> Path:
    dest = unique_dest(dest_dir, src.name)
    if dry_run:
        return dest
    if mode == "copy":
        shutil.copy2(src, dest)
    elif mode == "move":
        shutil.move(str(src), dest)
    elif mode == "symlink":
        dest.symlink_to(src)
    else:
        raise ValueError(f"Unsupported mode: {mode}")
    return dest


def main() -> None:
    args = parse_args()
    sources = [Path(p) for p in (args.source or [])]
    if not sources:
        raise SystemExit("No --source provided.")

    inbox = Path(args.inbox).expanduser().resolve()
    inbox.mkdir(parents=True, exist_ok=True)

    allow_patterns = load_patterns(args.allow_file, args.allow)
    deny_patterns = load_patterns(args.deny_file, args.deny)
    skip_sources = load_skip_list(args.skip_list)

    manifest = []
    staged_files = 0
    staged_bytes = 0

    for src in iter_files(sources):
        if skip_sources and str(src.resolve()) in skip_sources:
            continue
        if allow_patterns and not matches(src, allow_patterns):
            continue
        if deny_patterns and matches(src, deny_patterns):
            continue
        try:
            size = src.stat().st_size
        except Exception:
            size = 0

        if args.max_files and staged_files >= args.max_files:
            break
        if args.max_bytes and staged_bytes + size > args.max_bytes:
            break

        dest = stage_file(src, inbox, args.mode, args.dry_run)
        manifest.append(
            {
                "source": str(src),
                "dest": str(dest),
                "size": size,
                "mode": args.mode,
                "dry_run": args.dry_run,
            }
        )
        staged_files += 1
        staged_bytes += size

    manifest_path = inbox / "inbox_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Staged files: {staged_files}")
    print(f"Total bytes: {staged_bytes}")
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
