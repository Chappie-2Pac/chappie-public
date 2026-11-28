#!/usr/bin/env python3
"""Repair training-unit exports without silently discarding source text.

The original export path used hard string slicing for long units.  This tool
keeps the source record, splits oversized text at readable boundaries, and
emits a machine-readable report.  It never overwrites the input by default.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


DEFAULT_MAX_CHARS = 2048
MIN_MAX_CHARS = 256
MIN_FINAL_SEGMENT_CHARS = 200
TRAILING_CUT_RE = re.compile(r"(?:\.\.\.|…|\[\s*(?:cut|truncated|abgeschnitten)\s*\])\s*$", re.I)


def _validate_max_chars(max_chars: int) -> None:
    if isinstance(max_chars, bool) or not isinstance(max_chars, int):
        raise ValueError("max_chars must be an integer")
    if max_chars < MIN_MAX_CHARS:
        raise ValueError(f"max_chars must be at least {MIN_MAX_CHARS}")


def _preferred_cut(text: str, limit: int) -> int:
    boundaries = ("\n\n", "\n", ". ", "; ", " ")
    cuts: list[int] = []
    for boundary in boundaries:
        last_start = text.rfind(boundary, 0, limit - len(boundary) + 1)
        if last_start >= 0:
            cuts.append(last_start + len(boundary))
    cut = max(cuts, default=0)
    if cut < max(1, limit // 2):
        return limit
    return cut


def _record_id(record: dict[str, Any], fallback_id: str) -> str:
    value = record.get("id")
    if isinstance(value, str) and value.strip():
        return value
    return fallback_id


def _paths_alias(left: Path, right: Path) -> bool:
    if left.resolve() == right.resolve():
        return True
    try:
        return left.exists() and right.exists() and left.samefile(right)
    except OSError:
        return False


def _reject_path_aliases(input_path: Path, output_path: Path, report_path: Path) -> None:
    paths = (("input", input_path), ("output", output_path), ("report", report_path))
    for index, (left_name, left_path) in enumerate(paths):
        for right_name, right_path in paths[index + 1 :]:
            if _paths_alias(left_path, right_path):
                raise ValueError(f"{left_name} and {right_name} paths must be distinct")


def split_readable(text: str, max_chars: int) -> list[str]:
    """Split text exactly, preferring semantic boundaries."""
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    _validate_max_chars(max_chars)
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    segments: list[str] = []
    rest = text
    while len(rest) > max_chars:
        # Keep at least MIN_FINAL_SEGMENT_CHARS for the final segment whenever
        # the remaining text is short enough that a normal max-sized cut would
        # leave a tiny tail. The cut itself remains within max_chars.
        cut_limit = min(max_chars, len(rest) - MIN_FINAL_SEGMENT_CHARS)
        cut = _preferred_cut(rest, cut_limit)
        segment = rest[:cut]
        segments.append(segment)
        rest = rest[cut:]
    if rest:
        segments.append(rest)
    return segments


def repair_record(
    record: dict[str, Any], max_chars: int, fallback_id: str = "unit"
) -> tuple[list[dict[str, Any]], str]:
    _validate_max_chars(max_chars)
    text = record.get("text")
    if not isinstance(text, str):
        return [], "invalid_text"
    if not text.strip():
        return [], "empty_text"
    if TRAILING_CUT_RE.search(text):
        return [record], "review_trailing_cut_marker"

    parts = split_readable(text, max_chars)
    if len(parts) == 1:
        return [record], "unchanged"

    output: list[dict[str, Any]] = []
    base_id = _record_id(record, fallback_id)
    for index, part in enumerate(parts, start=1):
        item = dict(record)
        item["id"] = f"{base_id}::segment-{index:03d}"
        item["text"] = part
        item["segment_of"] = base_id
        item["segment_index"] = index
        item["segment_count"] = len(parts)
        item["repair_status"] = "segmented_without_loss"
        output.append(item)
    return output, "segmented_without_loss"


def process(input_path: Path, output_path: Path, report_path: Path, max_chars: int) -> dict[str, Any]:
    _validate_max_chars(max_chars)
    input_path = Path(input_path)
    output_path = Path(output_path)
    report_path = Path(report_path)
    _reject_path_aliases(input_path, output_path, report_path)

    counts = {"input": 0, "output": 0, "unchanged": 0, "segmented_without_loss": 0, "review_trailing_cut_marker": 0, "empty_text": 0, "invalid_text": 0}
    repaired_records: list[dict[str, Any]] = []
    seen_record_ids: set[str] = set()
    seen_output_ids: set[str] = set()
    with input_path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            counts["input"] += 1
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                counts["invalid_text"] += 1
                continue
            if not isinstance(record, dict):
                counts["invalid_text"] += 1
                continue
            record = dict(record)
            record["id"] = _record_id(record, f"line-{line_number}")
            if record["id"] in seen_record_ids:
                raise ValueError(f"duplicate record id: {record['id']}")
            seen_record_ids.add(record["id"])
            repaired, status = repair_record(record, max_chars, fallback_id=f"line-{line_number}")
            counts[status] += 1
            for item in repaired:
                item_id = item.get("id")
                if not isinstance(item_id, str) or item_id in seen_output_ids:
                    raise ValueError(f"duplicate output id: {item_id!r}")
                seen_output_ids.add(item_id)
                repaired_records.append(item)

    counts["output"] = len(repaired_records)
    with output_path.open("w", encoding="utf-8") as destination:
        for item in repaired_records:
            destination.write(json.dumps(item, ensure_ascii=False) + "\n")
    report = {"schema": 1, "input": str(input_path), "output": str(output_path), "max_chars": max_chars, "counts": counts}
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    args = parser.parse_args()
    try:
        _validate_max_chars(args.max_chars)
    except ValueError as error:
        parser.error(str(error))
    report = process(args.input, args.output, args.report, args.max_chars)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
