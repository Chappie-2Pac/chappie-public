#!/usr/bin/env python3
"""
Refresh deterministic LLM knowledge bases (docs + code).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.settings_store import load_settings


DEFAULT_DOC_SOURCES = [
    "README.md",
    "BENUTZER_DOKUMENTATION.md",
    "ENTWICKLER_DOKUMENTATION.md",
    "LEARN_BOOK.md",
    "CHAPPIE_EXECUTION_CONTRACT.md",
    "CHAPPIE_PROJEKT_DOKUMENTATION.md",
    "CHAPPIE_INVENTORY.md",
    "CURATION_PLAYBOOK.md",
    "CONTEXT_CAPSULE.md",
    "final_plan.md",
    "MISTRAL_COPILOT_DRAFT.md",
    "help",
    "assistants",
    "Projektideen",
]

DEFAULT_CODE_SOURCES = [
    "chappie_core",
    "interfaces",
    "workflows",
    "scripts",
    "memory",
    "reasoning",
    "tests",
]

CODE_ALLOW_EXT = [".py", ".yaml", ".yml", ".toml"]


def _filter_sources(items: Iterable[str]) -> List[str]:
    existing: List[str] = []
    missing: List[str] = []
    for raw in items:
        path = Path(raw)
        if path.exists():
            existing.append(str(path))
        else:
            missing.append(str(path))
    if missing:
        print("[KB Refresh] Skipping missing sources:")
        for item in missing:
            print(f"  - {item}")
    return existing


def _run(cmd: List[str]) -> None:
    result = subprocess.run(cmd, cwd=ROOT, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"Command failed (rc={result.returncode}): {' '.join(cmd)}")


def _build_units(
    *,
    sources: List[str],
    output: Path,
    allow_ext: Optional[List[str]] = None,
    min_chars: Optional[int] = None,
    max_input_chars: Optional[int] = None,
    max_output_chars: Optional[int] = None,
    max_units: Optional[int] = None,
) -> None:
    if not sources:
        raise RuntimeError("No sources provided for KB units.")
    cmd = [sys.executable, "scripts/build_teaching_units.py", "--output", str(output)]
    for source in sources:
        cmd.extend(["--source", source])
    if allow_ext:
        for ext in allow_ext:
            cmd.extend(["--allow-ext", ext])
    if min_chars is not None:
        cmd.extend(["--min-chars", str(min_chars)])
    if max_input_chars is not None:
        cmd.extend(["--max-input-chars", str(max_input_chars)])
    if max_output_chars is not None:
        cmd.extend(["--max-output-chars", str(max_output_chars)])
    if max_units is not None and max_units > 0:
        cmd.extend(["--max-units", str(max_units)])
    _run(cmd)


def _train_kb(
    *,
    input_path: Path,
    output_path: Path,
    dedup: bool,
    max_entries: Optional[int],
    max_keywords: Optional[int],
    min_chars: Optional[int],
) -> None:
    cmd = [
        sys.executable,
        "scripts/chappie_llm_train.py",
        "--input",
        str(input_path),
        "--output",
        str(output_path),
    ]
    if dedup:
        cmd.append("--dedup")
    if max_entries is not None:
        cmd.extend(["--max-entries", str(max_entries)])
    if max_keywords is not None:
        cmd.extend(["--max-keywords", str(max_keywords)])
    if min_chars is not None:
        cmd.extend(["--min-chars", str(min_chars)])
    _run(cmd)


def _verify(paths: Iterable[Path]) -> int:
    ok = True
    for path in paths:
        if not path.exists() or path.stat().st_size == 0:
            print(f"[KB Refresh] Missing output: {path}")
            ok = False
        else:
            print(f"[KB Refresh] OK: {path}")
    return 0 if ok else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh deterministic LLM KBs (docs + code).")
    parser.add_argument("--docs", action="store_true", help="Refresh docs KB")
    parser.add_argument("--code", action="store_true", help="Refresh code KB")
    parser.add_argument("--docs-source", action="append", help="Docs source file/dir (repeatable)")
    parser.add_argument("--code-source", action="append", help="Code source dir (repeatable)")
    parser.add_argument("--docs-units", default="storage/llm/chappie_training_units.jsonl")
    parser.add_argument("--code-units", default="storage/llm/chappie_code_units.jsonl")
    parser.add_argument("--docs-output", default="")
    parser.add_argument("--code-output", default="")
    parser.add_argument("--no-build", action="store_true", help="Skip building units")
    parser.add_argument("--no-train", action="store_true", help="Skip KB training")
    parser.add_argument("--dedup", dest="dedup", action="store_true", default=True)
    parser.add_argument("--no-dedup", dest="dedup", action="store_false")
    parser.add_argument("--max-entries", type=int)
    parser.add_argument("--max-keywords", type=int)
    parser.add_argument("--min-chars", type=int)
    parser.add_argument("--max-input-chars", type=int)
    parser.add_argument("--max-output-chars", type=int)
    parser.add_argument("--max-units", type=int)
    parser.add_argument("--verify-only", action="store_true", help="Only verify outputs")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    target_docs = args.docs or not (args.docs or args.code)
    target_code = args.code or not (args.docs or args.code)

    settings = load_settings()
    docs_output = (
        args.docs_output
        or settings.get("llm_interface_kb_path_docs")
        or settings.get("llm_interface_kb_path")
        or "storage/llm/knowledge_base.jsonl"
    )
    code_output = (
        args.code_output
        or settings.get("llm_interface_kb_path_code")
        or "storage/llm/knowledge_base_code.jsonl"
    )

    docs_units = Path(args.docs_units)
    code_units = Path(args.code_units)
    docs_output_path = Path(docs_output)
    code_output_path = Path(code_output)

    if args.verify_only:
        targets: List[Path] = []
        if target_docs:
            targets.append(docs_output_path)
        if target_code:
            targets.append(code_output_path)
        return _verify(targets)

    if target_docs:
        if not args.no_build:
            sources = _filter_sources(args.docs_source or DEFAULT_DOC_SOURCES)
            _build_units(
                sources=sources,
                output=docs_units,
                min_chars=args.min_chars,
                max_input_chars=args.max_input_chars,
                max_output_chars=args.max_output_chars,
                max_units=args.max_units,
            )
        if not args.no_train:
            _train_kb(
                input_path=docs_units,
                output_path=docs_output_path,
                dedup=args.dedup,
                max_entries=args.max_entries,
                max_keywords=args.max_keywords,
                min_chars=args.min_chars,
            )

    if target_code:
        if not args.no_build:
            sources = _filter_sources(args.code_source or DEFAULT_CODE_SOURCES)
            _build_units(
                sources=sources,
                output=code_units,
                allow_ext=CODE_ALLOW_EXT,
                min_chars=args.min_chars,
                max_input_chars=args.max_input_chars,
                max_output_chars=args.max_output_chars,
                max_units=args.max_units,
            )
        if not args.no_train:
            _train_kb(
                input_path=code_units,
                output_path=code_output_path,
                dedup=args.dedup,
                max_entries=args.max_entries,
                max_keywords=args.max_keywords,
                min_chars=args.min_chars,
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
