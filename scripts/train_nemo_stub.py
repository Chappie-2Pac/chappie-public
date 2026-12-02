#!/usr/bin/env python3
"""
NeMo backend stub (no-op training).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="NeMo training stub")
    parser.add_argument("--dataset", required=True, help="JSONL dataset path")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--model-id", default="nemo-stub", help="Model id label")
    parser.add_argument("--allow-cpu", action="store_true", help="Allow CPU fallback")
    return parser.parse_args()


def _validate_dataset(path: Path) -> list[str]:
    violations: list[str] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                row = json.loads(raw)
            except json.JSONDecodeError:
                violations.append(f"line {line_number}: invalid JSON")
                continue
            if not isinstance(row, dict):
                violations.append(f"line {line_number}: record is not an object")
                continue
            if row.get("quality_status") not in (None, "accepted"):
                violations.append(f"line {line_number}: non-accepted quality status")
            if row.get("provenance_status") == "review":
                violations.append(f"line {line_number}: review provenance")
            if row.get("decision") in {"drop", "reject", "rejected"}:
                violations.append(f"line {line_number}: rejected decision")
    return violations


def main() -> int:
    args = parse_args()
    dataset_path = Path(args.dataset)
    if not dataset_path.exists():
        print(f"[NeMoStub] Missing dataset: {dataset_path}", file=sys.stderr)
        return 1
    violations = _validate_dataset(dataset_path)
    if violations:
        print(
            "[NeMoStub] Refusing review/rejected dataset records: "
            + "; ".join(violations[:5]),
            file=sys.stderr,
        )
        return 2
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "model_id": args.model_id,
        "dataset_path": str(dataset_path),
        "status": "stub",
        "note": "NeMo backend stub; no training executed.",
    }
    meta_path = output_dir / "train_nemo_stub.json"
    meta_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"[NeMoStub] Wrote metadata: {meta_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
