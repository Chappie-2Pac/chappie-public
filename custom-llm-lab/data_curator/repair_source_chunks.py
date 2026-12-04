#!/usr/bin/env python3
"""Repair text chunks from their local extracted source files.

The operation is deterministic and source-first: it never invents text and never
deletes a record merely because a chunk ends mid-sentence. Curated records pass
through unchanged; only ``text_chunk`` records with a matching local source are
re-chunked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

try:
    from semantic_chunker import semantic_chunks as _semantic_chunks
except ImportError:  # pragma: no cover - package/import-path compatibility
    from .semantic_chunker import semantic_chunks as _semantic_chunks


DEFAULT_MAX_CHARS = 1200
DEFAULT_OVERLAP_CHARS = 200
WATERMARK_RE = re.compile(r"(?:enrichmentors|growing through excellence)", re.I)


def _readable_end(text: str, start: int, limit: int) -> int:
    end = min(start + limit, len(text))
    if end >= len(text):
        return end
    candidate = text[start:end]
    boundaries = [
        candidate.rfind("\n\n"),
        candidate.rfind("\n"),
        candidate.rfind(". ") + 1,
        candidate.rfind("! ") + 1,
        candidate.rfind("? ") + 1,
        candidate.rfind("; ") + 1,
        candidate.rfind(" "),
    ]
    boundary = max(boundaries)
    if boundary >= max(1, int(limit * 0.6)):
        return start + boundary
    return end


def clean_source(text: str) -> tuple[str, list[str]]:
    """Remove only repeated, recognizable watermark lines."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n\n")
    lines = text.splitlines()
    normalized = Counter(line.strip() for line in lines if line.strip())
    removable = {
        line
        for line, count in normalized.items()
        if count >= 2 and WATERMARK_RE.search(line) and len(line) <= 160
    }
    if not removable:
        return text, []
    kept = [line for line in lines if line.strip() not in removable]
    cleaned = "\n".join(kept)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, sorted(removable)


def semantic_chunks(text: str, max_chars: int, overlap_chars: int) -> list[dict[str, Any]]:
    """Compatibility export for callers of the former repair helper."""
    return _semantic_chunks(text.strip(), max_chars, overlap_chars)


def _load_source(root: Path, topic: object) -> tuple[Path | None, str | None]:
    if not isinstance(topic, str) or not topic.strip():
        return None, None
    candidate = (root / topic).resolve()
    root_resolved = root.resolve()
    if root_resolved not in candidate.parents or not candidate.is_file():
        return None, None
    raw = candidate.read_text(encoding="utf-8", errors="ignore")
    return candidate, raw


def repair(input_path: Path, output_path: Path, report_path: Path, source_root: Path, max_chars: int, overlap_chars: int) -> dict[str, Any]:
    rows = [json.loads(line) for line in input_path.open(encoding="utf-8", errors="replace") if line.strip()]
    by_topic: dict[str, list[dict[str, Any]]] = defaultdict(list)
    passthrough: list[dict[str, Any]] = []
    for row in rows:
        if row.get("type") == "text_chunk" and isinstance(row.get("topic"), str):
            by_topic[row["topic"]].append(row)
        else:
            passthrough.append(row)

    output_rows = list(passthrough)
    source_reports: list[dict[str, Any]] = []
    missing_sources = 0
    rebuilt_sources = 0
    rebuilt_chunks = 0

    for topic, original_rows in sorted(by_topic.items()):
        source_path, raw = _load_source(source_root, topic)
        if source_path is None or raw is None:
            missing_sources += 1
            output_rows.extend({**row, "repair_status": "source_missing_review"} for row in original_rows)
            continue
        cleaned, removed_lines = clean_source(raw)
        source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        chunks = semantic_chunks(cleaned, max_chars, overlap_chars)
        rebuilt_sources += 1
        rebuilt_chunks += len(chunks)
        source_reports.append({
            "topic": topic,
            "source": str(source_path),
            "original_records": len(original_rows),
            "rebuilt_chunks": len(chunks),
            "raw_chars": len(raw),
            "cleaned_chars": len(cleaned),
            "removed_watermark_lines": removed_lines,
            "source_sha256": source_hash,
        })
        template = original_rows[0]
        for index, chunk in enumerate(chunks, start=1):
            item = dict(template)
            item["id"] = f"source:{source_hash[:16]}::chunk-{index:04d}"
            item["text"] = chunk["text"]
            item["source_file"] = source_path.name
            item["source_path"] = str(source_path)
            item["source_sha256"] = source_hash
            item["extraction_method"] = item.get("extraction_method") or "source_repair_local_text"
            item["chunk_index"] = index
            item["chunk_total"] = len(chunks)
            item["char_start"] = chunk["char_start"]
            item["char_end"] = chunk["char_end"]
            item["cleaned_char_start"] = chunk["char_start"]
            item["cleaned_char_end"] = chunk["char_end"]
            item["repair_status"] = "source_rechunked"
            item["removed_watermark_lines"] = removed_lines
            output_rows.append(item)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for row in output_rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    report = {
        "schema": 1,
        "input": str(input_path),
        "output": str(output_path),
        "source_root": str(source_root),
        "max_chars": max_chars,
        "overlap_chars": overlap_chars,
        "counts": {
            "input_records": len(rows),
            "passthrough_records": len(passthrough),
            "source_groups": len(by_topic),
            "rebuilt_sources": rebuilt_sources,
            "rebuilt_chunks": rebuilt_chunks,
            "missing_sources": missing_sources,
            "output_records": len(output_rows),
        },
        "sources": source_reports,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    parser.add_argument("--overlap-chars", type=int, default=DEFAULT_OVERLAP_CHARS)
    args = parser.parse_args()
    if args.max_chars < 256:
        parser.error("--max-chars must be at least 256")
    report = repair(args.input, args.output, args.report, args.source_root, args.max_chars, args.overlap_chars)
    print(json.dumps(report["counts"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
