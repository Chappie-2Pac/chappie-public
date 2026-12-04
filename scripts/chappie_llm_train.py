#!/usr/bin/env python3
"""
Build a lightweight knowledge base for the deterministic LLM interface.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _tokenize(text: str) -> List[str]:
    return [token for token in re.findall(r"[a-z0-9]+", text.lower()) if token]


def _hash_text(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _extract_keywords(text: str, max_keywords: int) -> List[str]:
    counts: Dict[str, int] = {}
    for token in _tokenize(text):
        counts[token] = counts.get(token, 0) + 1
    if not counts:
        return []
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [token for token, _ in ranked[: max(1, max_keywords)]]


def _load_jsonl(path: Path) -> Iterable[Tuple[Dict[str, object], str]]:
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            raw = line.strip()
            if not raw:
                continue
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                yield payload, raw


def _resolve_inputs(items: List[str]) -> List[Path]:
    paths: List[Path] = []
    for item in items:
        path = Path(item).expanduser()
        if path.is_dir():
            paths.extend(sorted(path.glob("*.jsonl")))
        elif path.is_file():
            paths.append(path)
    return paths


def _build_entry(
    payload: Dict[str, object],
    *,
    source_label: str,
    max_keywords: int,
) -> Optional[Dict[str, object]]:
    instruction = str(payload.get("instruction") or "").strip()
    input_text = str(payload.get("input") or "").strip()
    output_text = str(payload.get("output") or "").strip()
    topic = str(payload.get("topic") or "").strip()
    core_idea = str(payload.get("core_idea") or payload.get("summary") or "").strip()
    why_it_matters = str(payload.get("why_it_matters") or payload.get("rationale") or "").strip()
    steps = payload.get("steps") or payload.get("procedure") or payload.get("process")
    examples = payload.get("examples") or payload.get("example")
    tools = payload.get("tools")
    languages = payload.get("languages")
    hardware = payload.get("hardware_relevance")
    if instruction or input_text or output_text:
        text_parts = []
        if instruction:
            text_parts.append(f"Instruction: {instruction}")
        if input_text:
            text_parts.append(f"Input: {input_text}")
        if output_text:
            text_parts.append(f"Output: {output_text}")
        text = "\n".join(text_parts).strip()
        title = instruction or payload.get("title") or "Teaching unit"
        kind = "teaching_unit"
    else:
        structured_parts: List[str] = []
        if topic:
            structured_parts.append(f"Topic: {topic}")
        if core_idea:
            structured_parts.append(f"Core idea: {core_idea}")
        if why_it_matters:
            structured_parts.append(f"Why it matters: {why_it_matters}")
        if steps:
            if isinstance(steps, list):
                structured_parts.append("Steps: " + "; ".join(str(item) for item in steps if item))
            else:
                structured_parts.append(f"Steps: {steps}")
        if examples:
            if isinstance(examples, list):
                structured_parts.append("Examples: " + "; ".join(str(item) for item in examples if item))
            else:
                structured_parts.append(f"Examples: {examples}")
        if tools:
            if isinstance(tools, list):
                structured_parts.append("Tools: " + ", ".join(str(item) for item in tools if item))
            else:
                structured_parts.append(f"Tools: {tools}")
        if languages:
            if isinstance(languages, list):
                structured_parts.append("Languages: " + ", ".join(str(item) for item in languages if item))
            else:
                structured_parts.append(f"Languages: {languages}")
        if hardware:
            if isinstance(hardware, list):
                structured_parts.append("Hardware: " + ", ".join(str(item) for item in hardware if item))
            else:
                structured_parts.append(f"Hardware: {hardware}")
        if structured_parts:
            text = "\n".join(structured_parts).strip()
        else:
            raw_text = payload.get("text") or payload.get("content") or payload.get("body")
            text = str(raw_text or "").strip()
        title = payload.get("title") or payload.get("topic") or payload.get("name") or "Note"
        kind = str(payload.get("type") or payload.get("kind") or "note")
    if not text:
        return None
    keywords = payload.get("keywords")
    if not isinstance(keywords, list) or not keywords:
        keywords = _extract_keywords(text, max_keywords=max_keywords)
    source = payload.get("source") or payload.get("source_path") or payload.get("source_file") or source_label
    entry = {
        "id": payload.get("id") or _hash_text(text),
        "title": str(title),
        "text": text,
        "keywords": keywords,
        "source": source,
        "kind": kind,
        "created_at": payload.get("created_at") or _now_iso(),
    }
    return entry


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a knowledge base for the deterministic LLM interface.")
    parser.add_argument(
        "--input",
        action="append",
        help="Input JSONL file or folder (repeatable).",
    )
    parser.add_argument(
        "--output",
        default="storage/llm/knowledge_base.jsonl",
        help="Output knowledge base JSONL path.",
    )
    parser.add_argument("--max-entries", type=int, default=5000, help="Max entries to write.")
    parser.add_argument("--max-keywords", type=int, default=18, help="Max keywords per entry.")
    parser.add_argument("--min-chars", type=int, default=40, help="Minimum text length.")
    parser.add_argument("--dedup", action="store_true", help="Skip duplicate text entries.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    inputs = _resolve_inputs(args.input or [])
    if not inputs:
        print("[LLM Train] No input files provided.", file=sys.stderr)
        return 1
    output_path = Path(args.output).expanduser()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    max_entries = max(1, int(args.max_entries))
    max_keywords = max(1, int(args.max_keywords))
    min_chars = max(1, int(args.min_chars))
    dedup = bool(args.dedup)

    seen: set[str] = set()
    written = 0
    with output_path.open("w", encoding="utf-8") as handle:
        for path in inputs:
            source_label = str(path)
            for payload, _ in _load_jsonl(path):
                entry = _build_entry(payload, source_label=source_label, max_keywords=max_keywords)
                if not entry:
                    continue
                text = str(entry.get("text") or "")
                if len(text) < min_chars:
                    continue
                entry_id = str(entry.get("id") or "")
                if dedup:
                    if entry_id in seen:
                        continue
                    seen.add(entry_id)
                handle.write(json.dumps(entry, ensure_ascii=True) + "\n")
                written += 1
                if written >= max_entries:
                    break
            if written >= max_entries:
                break

    print(f"[LLM Train] Wrote {written} entries -> {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
