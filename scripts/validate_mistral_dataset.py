#!/usr/bin/env python3
"""Validate the self-supervised Mistral instruction JSONL format."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any


def validate(path: Path, max_input_chars: int, verify_sources: bool = False) -> dict[str, Any]:
    counts = Counter()
    ids: list[str] = []
    errors: list[dict[str, Any]] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line_number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            counts["records"] += 1
            try:
                row = json.loads(raw)
            except json.JSONDecodeError as exc:
                counts["invalid_json"] += 1
                errors.append({"line": line_number, "kind": "invalid_json", "detail": str(exc)})
                continue
            if not isinstance(row, dict):
                counts["invalid_record"] += 1
                errors.append({"line": line_number, "kind": "record_not_object"})
                continue

            row_errors: list[str] = []
            record_id = row.get("id")
            if not isinstance(record_id, str) or not record_id.strip():
                row_errors.append("missing_id")
            else:
                ids.append(record_id)
            if not isinstance(row.get("instruction"), str) or not row["instruction"].strip():
                row_errors.append("missing_instruction")
            text = row.get("input")
            if not isinstance(text, str) or not text.strip():
                row_errors.append("missing_input")
            elif len(text) > max_input_chars:
                row_errors.append("input_too_long")
            if row.get("output") != "":
                row_errors.append("unexpected_output_for_self_supervised_mode")
            if row.get("training_mode") != "self_supervised_continuation":
                row_errors.append("wrong_training_mode")
            if row.get("quality_status") not in (None, "accepted"):
                row_errors.append("non_accepted_quality_record_included")
            if row.get("provenance_status") == "review":
                row_errors.append("review_provenance_included")
            if row.get("decision") in {"drop", "reject", "rejected"}:
                row_errors.append("rejected_decision_included")
            for field in ("source_path", "source_sha256"):
                if not row.get(field):
                    row_errors.append(f"missing_{field}")
            if verify_sources and row.get("source_path") and row.get("source_sha256"):
                source = Path(str(row["source_path"]))
                if not source.is_file():
                    row_errors.append("source_not_found")
                else:
                    actual = hashlib.sha256(source.read_bytes()).hexdigest()
                    if actual != row["source_sha256"]:
                        row_errors.append("source_hash_mismatch")
            if row_errors:
                counts["invalid_schema"] += 1
                errors.append({"line": line_number, "kind": "invalid_schema", "errors": row_errors})

    duplicate_ids = len(ids) - len(set(ids))
    counts["duplicate_ids"] = duplicate_ids
    status = "ok" if not errors and duplicate_ids == 0 else "review"
    return {
        "input": str(path),
        "max_input_chars": max_input_chars,
        "counts": dict(counts),
        "errors": errors[:100],
        "status": status,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--max-input-chars", type=int, default=1644)
    parser.add_argument("--verify-sources", action="store_true")
    args = parser.parse_args()
    report = validate(args.input, args.max_input_chars, verify_sources=args.verify_sources)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "counts": report["counts"]}, ensure_ascii=False))
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
