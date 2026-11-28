#!/usr/bin/env python3
"""Validate that the exported JSONL has the semantics expected by local trainers.

This is deliberately dependency-light and never loads a model, tokenizer, or
network resource.  It exercises the formatting functions used by both local
trainer backends with chat templates disabled, which makes the contract
auditable and deterministic.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from collections import Counter
from pathlib import Path
from typing import Any


def _load_formatter(path: Path):
    spec = importlib.util.spec_from_file_location("local_trainer", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load trainer module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._format_record


def validate(dataset: Path, trainer_paths: list[Path]) -> dict[str, Any]:
    formatters = [(str(path), _load_formatter(path)) for path in trainer_paths]
    counts = Counter()
    errors: list[dict[str, Any]] = []

    with dataset.open(encoding="utf-8", errors="replace") as handle:
        for line_number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            counts["records"] += 1
            try:
                row = json.loads(raw)
            except json.JSONDecodeError as exc:
                errors.append({"line": line_number, "kind": "invalid_json", "detail": str(exc)})
                continue
            if not isinstance(row, dict):
                errors.append({"line": line_number, "kind": "record_not_object"})
                continue

            row_errors: list[str] = []
            if row.get("training_mode") != "self_supervised_continuation":
                row_errors.append("wrong_training_mode")
            if row.get("output") != "":
                row_errors.append("nonempty_output")
            instruction = row.get("instruction")
            input_text = row.get("input")
            if not isinstance(instruction, str) or not instruction.strip():
                row_errors.append("missing_instruction")
            if not isinstance(input_text, str) or not input_text.strip():
                row_errors.append("missing_input")

            if not row_errors:
                for trainer, formatter in formatters:
                    rendered = formatter(
                        row,
                        tokenizer=None,
                        chat_template="off",
                        text_mode="raw",
                        strip_source_excerpt=False,
                        system_prompt="",
                    ).get("text", "")
                    if not rendered.strip():
                        row_errors.append(f"{Path(trainer).name}:empty_render")
                    if instruction.strip() not in rendered:
                        row_errors.append(f"{Path(trainer).name}:instruction_lost")
                    if input_text.strip() not in rendered:
                        row_errors.append(f"{Path(trainer).name}:input_lost")
                    counts[f"formatted_{Path(trainer).stem}"] += 1
            if row_errors:
                counts["contract_errors"] += 1
                if len(errors) < 100:
                    errors.append({"line": line_number, "id": row.get("id"), "errors": row_errors})

    return {
        "input": str(dataset),
        "trainers": [str(path) for path in trainer_paths],
        "counts": dict(counts),
        "errors": errors,
        "status": "ok" if not errors else "review",
        "semantics": {
            "training_mode": "self_supervised_continuation",
            "output": "empty by contract",
            "loss_surface": "formatted causal text; no response-only masking",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument(
        "--trainer",
        type=Path,
        action="append",
        dest="trainers",
        default=[Path("scripts/train_transformers.py"), Path("scripts/train_unsloth.py")],
    )
    args = parser.parse_args()
    report = validate(args.input, args.trainers)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "counts": report["counts"]}, ensure_ascii=False))
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
