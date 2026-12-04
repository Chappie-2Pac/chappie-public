#!/usr/bin/env python3
"""Verify repaired text-chunk spans against their local cleaned sources."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom-llm-lab" / "data_curator"))
from repair_source_chunks import clean_source


def validate(path: Path) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    counts = Counter()
    errors: list[dict[str, Any]] = []
    for line_number, raw in enumerate(path.open(encoding="utf-8", errors="replace"), start=1):
        if not raw.strip():
            continue
        row = json.loads(raw)
        if row.get("repair_status") == "source_rechunked":
            groups[str(row.get("source_path", ""))].append({"line": line_number, "row": row})
    for source_name, entries in groups.items():
        source = Path(source_name)
        if not source.is_file():
            errors.append({"source": source_name, "kind": "source_missing"})
            continue
        raw_bytes = source.read_bytes()
        expected_hash = entries[0]["row"].get("source_sha256")
        if expected_hash and hashlib.sha256(raw_bytes).hexdigest() != expected_hash:
            errors.append({"source": source_name, "kind": "source_hash_mismatch"})
            continue
        cleaned, _ = clean_source(raw_bytes.decode("utf-8", errors="ignore"))
        cleaned = cleaned.strip()
        indices = []
        for entry in entries:
            row = entry["row"]
            start, end = row.get("char_start"), row.get("char_end")
            indices.append(row.get("chunk_index"))
            text = row.get("text", "")
            if not isinstance(start, int) or not isinstance(end, int) or not (0 <= start < end <= len(cleaned)):
                errors.append({"line": entry["line"], "source": source_name, "kind": "invalid_span"})
            elif cleaned[start:end] != text:
                errors.append({"line": entry["line"], "source": source_name, "kind": "span_text_mismatch"})
        expected = list(range(1, len(entries) + 1))
        if sorted(indices) != expected:
            errors.append({"source": source_name, "kind": "non_contiguous_chunk_indices", "indices": indices})
        counts["source_groups"] += 1
        counts["chunks"] += len(entries)
    counts["errors"] = len(errors)
    return {"input": str(path), "counts": dict(counts), "errors": errors[:100], "status": "ok" if not errors else "review"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = validate(args.input)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "counts": report["counts"]}, ensure_ascii=False))
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
