#!/usr/bin/env python3
"""
Filter files by keyword matches and optionally copy/move them.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


DEFAULT_TEXT_EXTS = {
    ".txt",
    ".md",
    ".rst",
    ".csv",
    ".tsv",
    ".json",
    ".yaml",
    ".yml",
    ".log",
    ".html",
    ".htm",
    ".py",
}

SKIP_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
}


def _parse_exts(raw: Optional[str], default: Optional[set[str]]) -> Optional[set[str]]:
    if raw is None:
        return default
    text = raw.strip().lower()
    if not text:
        return default
    if text == "all":
        return None
    exts = set()
    for item in text.replace(",", " ").split():
        item = item.strip().lower()
        if not item:
            continue
        if not item.startswith("."):
            item = f".{item}"
        exts.add(item)
    return exts or default


def _load_terms(items: Sequence[Optional[str]], csv: Optional[str], file_path: Optional[str]) -> List[str]:
    terms = []
    for item in items:
        if item:
            terms.append(item)
    if csv:
        for part in csv.replace(",", " ").split():
            part = part.strip()
            if part:
                terms.append(part)
    if file_path:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(path)
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            terms.append(line)
    return terms


def _iter_source_files(sources: List[str]) -> Iterable[Tuple[Path, Optional[Path]]]:
    for raw in sources:
        path = Path(raw).expanduser()
        if path.is_dir():
            for root, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for name in files:
                    yield Path(root) / name, path
        elif path.is_file():
            yield path, path.parent
        else:
            raise FileNotFoundError(path)


def _safe_target(dest_root: Path, src: Path, base_root: Optional[Path], preserve_tree: bool) -> Path:
    if preserve_tree and base_root:
        try:
            rel = src.relative_to(base_root)
        except ValueError:
            rel = src.name
        target = dest_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    dest_root.mkdir(parents=True, exist_ok=True)
    target = dest_root / src.name
    if not target.exists():
        return target
    stem = src.stem
    suffix = src.suffix
    counter = 1
    while True:
        candidate = dest_root / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def _match_keywords(
    text: str,
    *,
    include: List[str],
    exclude: List[str],
    match_all: bool,
    case_sensitive: bool,
) -> Tuple[bool, List[str], List[str]]:
    if not case_sensitive:
        text = text.lower()
        include_terms = [term.lower() for term in include]
        exclude_terms = [term.lower() for term in exclude]
    else:
        include_terms = list(include)
        exclude_terms = list(exclude)

    include_hits = [term for term in include_terms if term in text]
    exclude_hits = [term for term in exclude_terms if term and term in text]

    if exclude_hits:
        return False, include_hits, exclude_hits

    if match_all:
        return len(include_hits) == len(include_terms), include_hits, exclude_hits
    return bool(include_hits), include_hits, exclude_hits


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Filter files by keyword matches")
    parser.add_argument(
        "--source",
        action="append",
        required=True,
        help="File or directory path to scan (repeatable)",
    )
    parser.add_argument("--keyword", action="append", help="Keyword to include (repeatable)")
    parser.add_argument("--keywords", help="Comma-separated include keywords")
    parser.add_argument("--keywords-file", help="File with include keywords (one per line)")
    parser.add_argument("--exclude-keyword", action="append", help="Keyword to exclude (repeatable)")
    parser.add_argument("--exclude-keywords", help="Comma-separated exclude keywords")
    parser.add_argument("--exclude-keywords-file", help="File with exclude keywords (one per line)")
    parser.add_argument(
        "--match-all",
        action="store_true",
        help="Require all include keywords to match (default: any)",
    )
    parser.add_argument(
        "--case-sensitive",
        action="store_true",
        help="Case-sensitive keyword matching",
    )
    parser.add_argument(
        "--include-ext",
        help="Comma-separated extensions to include (default: common text types, use 'all' to disable)",
    )
    parser.add_argument(
        "--exclude-ext",
        help="Comma-separated extensions to exclude",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=5 * 1024 * 1024,
        help="Max file size in bytes (0 = no limit)",
    )
    parser.add_argument(
        "--mode",
        choices=["list", "copy", "move"],
        default="list",
        help="Action for matched files (default: list)",
    )
    parser.add_argument("--dest", help="Destination directory for copy/move modes")
    parser.add_argument(
        "--preserve-tree",
        action="store_true",
        help="Preserve source directory structure under destination",
    )
    parser.add_argument("--output", help="Write matched file entries to JSONL")
    parser.add_argument("--allowlist-out", help="Write matched paths to a file (one per line)")
    parser.add_argument("--report", help="Write summary report to JSON")
    parser.add_argument(
        "--print",
        action="store_true",
        help="Print matched file paths to stdout",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    include = _load_terms(args.keyword or [], args.keywords, args.keywords_file)
    exclude = _load_terms(args.exclude_keyword or [], args.exclude_keywords, args.exclude_keywords_file)
    if not include:
        print("No include keywords provided.", file=sys.stderr)
        return 1

    include_exts = _parse_exts(args.include_ext, DEFAULT_TEXT_EXTS.copy())
    exclude_exts = _parse_exts(args.exclude_ext, set())
    if include_exts and exclude_exts:
        include_exts = {ext for ext in include_exts if ext not in exclude_exts}

    if args.mode in {"copy", "move"} and not args.dest:
        print("--dest is required for copy/move mode.", file=sys.stderr)
        return 1

    output_path = Path(args.output) if args.output else None
    allowlist_path = Path(args.allowlist_out) if args.allowlist_out else None
    report_path = Path(args.report) if args.report else None
    dest_root = Path(args.dest).expanduser() if args.dest else None

    stats = {
        "total": 0,
        "matched": 0,
        "skipped_ext": 0,
        "skipped_size": 0,
        "errors": 0,
    }
    errors: List[str] = []
    matches: List[Dict[str, object]] = []

    out_handle = None
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out_handle = output_path.open("w", encoding="utf-8")

    allowlist_handle = None
    if allowlist_path:
        allowlist_path.parent.mkdir(parents=True, exist_ok=True)
        allowlist_handle = allowlist_path.open("w", encoding="utf-8")

    try:
        for path, base_root in _iter_source_files(args.source):
            stats["total"] += 1
            ext = path.suffix.lower()
            if include_exts is not None and ext not in include_exts:
                stats["skipped_ext"] += 1
                continue
            if exclude_exts and ext in exclude_exts:
                stats["skipped_ext"] += 1
                continue
            try:
                size = path.stat().st_size
            except OSError as exc:
                errors.append(f"{path}: {exc}")
                stats["errors"] += 1
                continue
            if args.max_bytes and size > args.max_bytes:
                stats["skipped_size"] += 1
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError as exc:
                errors.append(f"{path}: {exc}")
                stats["errors"] += 1
                continue

            matched, include_hits, exclude_hits = _match_keywords(
                text,
                include=include,
                exclude=exclude,
                match_all=bool(args.match_all),
                case_sensitive=bool(args.case_sensitive),
            )
            if not matched:
                continue

            stats["matched"] += 1
            record = {
                "path": str(path),
                "name": path.name,
                "extension": ext.lstrip("."),
                "size": size,
                "include_hits": include_hits,
                "exclude_hits": exclude_hits,
            }
            matches.append(record)
            if out_handle:
                out_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            if allowlist_handle:
                allowlist_handle.write(str(path) + "\n")
            if args.print:
                print(path)
            if dest_root and args.mode in {"copy", "move"}:
                target = _safe_target(dest_root, path, base_root, bool(args.preserve_tree))
                if args.mode == "copy":
                    shutil.copy2(path, target)
                else:
                    shutil.move(path, target)
    finally:
        if out_handle:
            out_handle.close()
        if allowlist_handle:
            allowlist_handle.close()

    if errors:
        for err in errors:
            print(f"[Error] {err}", file=sys.stderr)

    stats["errors"] = len(errors)
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = f"[Filter] matched={stats['matched']} total={stats['total']} skipped_ext={stats['skipped_ext']} "
    summary += f"skipped_size={stats['skipped_size']} errors={stats['errors']}"
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
