#!/usr/bin/env python3
"""
Interactive review tool for classified.jsonl -> classified_verified.jsonl.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Iterable, Optional


DEFAULT_INCLUDE = "REVIEW,REVIEW_ARCHIVE"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Review classification decisions")
    parser.add_argument(
        "--workspace",
        default=".",
        help="Pipeline workspace directory",
    )
    parser.add_argument(
        "--input",
        default="classified.jsonl",
        help="Input JSONL file",
    )
    parser.add_argument(
        "--output",
        default="classified_verified.jsonl",
        help="Output JSONL file",
    )
    parser.add_argument(
        "--include",
        default=DEFAULT_INCLUDE,
        help="Comma-separated decisions to review (default: REVIEW,REVIEW_ARCHIVE)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from existing output file",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Limit number of review prompts",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Apply a default decision without prompting",
    )
    parser.add_argument(
        "--default-decision",
        choices=["keep", "allow", "block", "review", "skip"],
        default="keep",
        help="Default decision for non-interactive runs (default: keep)",
    )
    return parser.parse_args()


def load_jsonl(path: Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def record_key(record: dict) -> Optional[str]:
    return record.get("path") or record.get("name")


def prompt_decision(record: dict) -> Optional[str]:
    name = record.get("name", "")
    path = record.get("path", "")
    size = record.get("size", "")
    decision = record.get("decision", "")

    print("-" * 80)
    print(f"Name:     {name}")
    print(f"Path:     {path}")
    print(f"Size:     {size}")
    print(f"Decision: {decision}")
    print("Actions: [k]eep/allow, [b]lock, [r]eview, [s]kip, [q]uit")

    while True:
        choice = input("> ").strip().lower()
        if choice in {"", "s"}:
            return decision
        if choice == "k":
            return "ALLOW"
        if choice == "b":
            return "BLOCK"
        if choice == "r":
            return "REVIEW"
        if choice == "q":
            return None
        print("Invalid choice. Use k/b/r/s/q.")


def apply_default_decision(decision: str, default_action: str) -> str:
    action = default_action.lower()
    if action == "keep" or action == "skip":
        return decision
    if action == "allow":
        return "ALLOW"
    if action == "block":
        return "BLOCK"
    if action == "review":
        return "REVIEW"
    return decision


def main() -> None:
    args = parse_args()
    workspace = Path(args.workspace)
    input_path = workspace / args.input
    output_path = workspace / args.output

    if not input_path.exists():
        raise FileNotFoundError(input_path)

    include = {item.strip().upper() for item in args.include.split(",") if item.strip()}
    non_interactive = args.non_interactive or not sys.stdin.isatty()

    processed = set()
    if args.resume and output_path.exists():
        for item in load_jsonl(output_path):
            key = record_key(item)
            if key:
                processed.add(key)

    mode = "a" if args.resume and output_path.exists() else "w"
    reviewed = 0
    written = 0
    skipped = 0

    with output_path.open(mode, encoding="utf-8") as out:
        for record in load_jsonl(input_path):
            key = record_key(record)
            if key and key in processed:
                skipped += 1
                continue

            decision = (record.get("decision") or "").upper()
            if decision in include:
                reviewed += 1
                if non_interactive:
                    record["decision"] = apply_default_decision(decision, args.default_decision)
                else:
                    new_decision = prompt_decision(record)
                    if new_decision is None:
                        break
                    record["decision"] = new_decision

            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            written += 1

            if args.limit and reviewed >= args.limit:
                break

    print("-" * 80)
    print(f"Reviewed: {reviewed}")
    print(f"Written:  {written}")
    print(f"Skipped:  {skipped}")
    print(f"Output:   {output_path.resolve()}")


if __name__ == "__main__":
    main()
