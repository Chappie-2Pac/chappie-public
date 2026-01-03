#!/usr/bin/env python3
"""
Convert chat logs into training-ready JSONL teaching units.

Supported formats:
- role-prefix text (e.g. "User: ...", "Assistant: ...")
- JSON / JSONL with {"role": "user|assistant|system", "content": "..."}
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

ROLE_ALIASES = {
    "user": {"user", "human", "u"},
    "assistant": {"assistant", "ai", "bot"},
    "system": {"system", "sys"},
}
DEFAULT_EXTS = {".txt", ".md", ".json", ".jsonl"}
ROLE_PREFIX_RE = re.compile(r"^\s*(user|assistant|system|human|ai|bot)\s*:\s*(.*)$", re.I)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert chat logs to teaching units JSONL")
    parser.add_argument("--input", action="append", required=True, help="Input file or directory")
    parser.add_argument("--output", required=True, help="Output JSONL path")
    parser.add_argument(
        "--format",
        choices=["auto", "role-prefix", "json"],
        default="auto",
        help="Input format (default: auto)",
    )
    parser.add_argument(
        "--allow-ext",
        action="append",
        help="Allowed file extensions when input is a directory (repeatable)",
    )
    parser.add_argument(
        "--include-system",
        action="store_true",
        help="Include system messages as context",
    )
    parser.add_argument(
        "--system-mode",
        choices=["prepend_instruction", "prepend_input"],
        default="prepend_input",
        help="Where to inject system context (default: prepend_input)",
    )
    parser.add_argument("--min-user-chars", type=int, default=3)
    parser.add_argument("--min-assistant-chars", type=int, default=3)
    parser.add_argument("--max-units", type=int, default=0, help="Limit total units (0 = no limit)")
    return parser.parse_args()


def _normalize_role(raw: str) -> Optional[str]:
    role = (raw or "").strip().lower()
    for canonical, aliases in ROLE_ALIASES.items():
        if role == canonical or role in aliases:
            return canonical
    return None


def _iter_input_files(inputs: Iterable[str], allowed_exts: set[str]) -> Iterable[Path]:
    for raw in inputs:
        path = Path(raw).expanduser()
        if path.is_file():
            yield path
            continue
        if not path.is_dir():
            continue
        for child in path.rglob("*"):
            if child.is_file() and child.suffix.lower() in allowed_exts:
                yield child


def _parse_role_prefix_text(text: str) -> List[Dict[str, str]]:
    messages: List[Dict[str, str]] = []
    current_role = None
    buffer: List[str] = []

    def flush() -> None:
        nonlocal buffer, current_role
        if current_role and buffer:
            content = "\n".join(buffer).strip()
            if content:
                messages.append({"role": current_role, "content": content})
        buffer = []

    for line in text.splitlines():
        match = ROLE_PREFIX_RE.match(line)
        if match:
            flush()
            current_role = _normalize_role(match.group(1))
            rest = match.group(2).strip()
            if rest:
                buffer.append(rest)
            continue
        if current_role:
            buffer.append(line)

    flush()
    return messages


def _parse_json_messages(payload: object) -> List[Dict[str, str]]:
    if isinstance(payload, dict):
        if isinstance(payload.get("messages"), list):
            payload = payload["messages"]
        elif isinstance(payload.get("conversation"), list):
            payload = payload["conversation"]

    if not isinstance(payload, list):
        return []

    messages: List[Dict[str, str]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        role = _normalize_role(str(item.get("role", "")))
        content = item.get("content")
        if role and isinstance(content, str):
            messages.append({"role": role, "content": content.strip()})
    return messages


def _load_messages(path: Path, fmt: str) -> List[Dict[str, str]]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if fmt == "json" or (fmt == "auto" and path.suffix.lower() in {".json", ".jsonl"}):
        if path.suffix.lower() == ".jsonl":
            messages: List[Dict[str, str]] = []
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                messages.extend(_parse_json_messages(payload))
            return messages
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return []
        return _parse_json_messages(payload)
    return _parse_role_prefix_text(text)


def _build_units(
    messages: List[Dict[str, str]],
    *,
    source: str,
    include_system: bool,
    system_mode: str,
    min_user_chars: int,
    min_assistant_chars: int,
    max_units: int,
) -> List[Dict[str, object]]:
    units: List[Dict[str, object]] = []
    system_messages: List[str] = []
    pending_user: List[str] = []

    for idx, msg in enumerate(messages):
        role = msg.get("role")
        content = (msg.get("content") or "").strip()
        if not content:
            continue
        if role == "system":
            if include_system:
                system_messages.append(content)
            continue
        if role == "user":
            pending_user.append(content)
            continue
        if role != "assistant":
            continue
        if not pending_user:
            continue

        instruction = "\n\n".join(pending_user).strip()
        pending_user = []
        output = content
        if len(instruction) < min_user_chars or len(output) < min_assistant_chars:
            continue

        system_text = "\n\n".join(system_messages).strip() if include_system else ""
        input_text = ""
        if system_text:
            if system_mode == "prepend_instruction":
                instruction = f"{system_text}\n\n{instruction}"
            else:
                input_text = system_text

        text_value = f"{instruction}\n\n{output}".strip()
        units.append(
            {
                "instruction": instruction,
                "input": input_text,
                "output": output,
                "text": text_value,
                "source": source,
                "turn_index": idx,
            }
        )
        if max_units and len(units) >= max_units:
            break

    return units


def main() -> None:
    args = parse_args()
    allowed_exts = set(DEFAULT_EXTS)
    if args.allow_ext:
        allowed_exts |= {f".{ext.lstrip('.')}" for ext in args.allow_ext if ext}

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    total_units = 0
    with output_path.open("w", encoding="utf-8") as handle:
        for path in _iter_input_files(args.input, allowed_exts):
            try:
                messages = _load_messages(path, args.format)
            except Exception:
                continue
            units = _build_units(
                messages,
                source=str(path),
                include_system=args.include_system,
                system_mode=args.system_mode,
                min_user_chars=args.min_user_chars,
                min_assistant_chars=args.min_assistant_chars,
                max_units=args.max_units,
            )
            for unit in units:
                handle.write(json.dumps(unit, ensure_ascii=False) + "\n")
            total_units += len(units)
            if args.max_units and total_units >= args.max_units:
                break

    print(f"[ChatLog] Wrote {total_units} units -> {output_path}")


if __name__ == "__main__":
    main()
