#!/usr/bin/env python3
"""
Delete or move original sources and/or inbox files based on an inbox manifest.
"""

from __future__ import annotations

import argparse
import json
import shutil
from typing import Optional
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cleanup sources staged into inbox")
    parser.add_argument(
        "--manifest",
        required=True,
        help="Path to inbox_manifest.json",
    )
    parser.add_argument(
        "--delete-sources",
        action="store_true",
        help="Delete original source files",
    )
    parser.add_argument(
        "--move-sources",
        action="store_true",
        help="Move original source files to --move-dest",
    )
    parser.add_argument(
        "--move-dest",
        help="Destination root for --move-sources",
    )
    parser.add_argument(
        "--source-root",
        help="Optional source root to preserve relative paths when moving",
    )
    parser.add_argument(
        "--delete-inbox",
        action="store_true",
        help="Delete staged inbox files",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be deleted without removing anything",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Actually delete files (required unless --dry-run)",
    )
    return parser.parse_args()


def delete_path(path: Path, dry_run: bool) -> bool:
    if not path.exists():
        return False
    if dry_run:
        return True
    try:
        if path.is_dir():
            for item in path.iterdir():
                if item.is_dir():
                    delete_path(item, dry_run=False)
                else:
                    item.unlink(missing_ok=True)
            path.rmdir()
        else:
            path.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def move_path(
    path: Path,
    *,
    dest_root: Path,
    source_root: Optional[Path],
    dry_run: bool,
) -> bool:
    if not path.exists():
        return False
    try:
        if source_root:
            try:
                rel = path.resolve().relative_to(source_root.resolve())
            except Exception:
                rel = Path(path.name)
        else:
            rel = Path(path.name)
        target = dest_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            stem = target.stem
            suffix = target.suffix
            counter = 1
            while True:
                candidate = target.with_name(f"{stem}_dup{counter}{suffix}")
                if not candidate.exists():
                    target = candidate
                    break
                counter += 1
        if dry_run:
            return True
        shutil.move(str(path), str(target))
        return True
    except Exception:
        return False


def main() -> None:
    args = parse_args()
    manifest_path = Path(args.manifest)
    if not manifest_path.exists():
        raise FileNotFoundError(manifest_path)
    if not args.dry_run and not args.confirm:
        raise SystemExit("Refusing to delete without --confirm (or use --dry-run).")
    if args.delete_sources and args.move_sources:
        raise SystemExit("Choose either --delete-sources or --move-sources, not both.")
    if args.move_sources and not args.move_dest:
        raise SystemExit("--move-sources requires --move-dest.")
    if not args.delete_sources and not args.move_sources and not args.delete_inbox:
        raise SystemExit(
            "Nothing to delete or move. Use --delete-sources/--move-sources and/or --delete-inbox."
        )

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    total = 0
    deleted_sources = 0
    moved_sources = 0
    deleted_inbox = 0
    dest_root = Path(args.move_dest) if args.move_dest else None
    source_root = Path(args.source_root).expanduser().resolve() if args.source_root else None

    for item in payload:
        source = Path(item.get("source", ""))
        dest = Path(item.get("dest", ""))
        total += 1
        if args.delete_sources and source.exists():
            if delete_path(source, args.dry_run):
                deleted_sources += 1
        if args.move_sources and source.exists() and dest_root:
            if move_path(source, dest_root=dest_root, source_root=source_root, dry_run=args.dry_run):
                moved_sources += 1
        if args.delete_inbox and dest.exists():
            if delete_path(dest, args.dry_run):
                deleted_inbox += 1

    print(f"Entries: {total}")
    print(f"Deleted sources: {deleted_sources}")
    if moved_sources:
        print(f"Moved sources: {moved_sources}")
    print(f"Deleted inbox files: {deleted_inbox}")


if __name__ == "__main__":
    main()
