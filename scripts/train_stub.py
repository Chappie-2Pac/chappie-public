#!/usr/bin/env python3
"""
Stub trainer for environments without heavy training dependencies.
Creates a minimal output directory with metadata.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stub trainer (no-op training)")
    parser.add_argument(
        "--model-id",
        default="stub-model",
        help="Model id or label",
    )
    parser.add_argument(
        "--dataset",
        default="training_ready_units.jsonl",
        help="JSONL dataset path",
    )
    parser.add_argument(
        "--output-dir",
        default="storage/models/stub",
        help="Output directory for stub model",
    )
    parser.add_argument(
        "--allow-cpu",
        action="store_true",
        help="Allow CPU fallback (no-op for stub trainer)",
    )
    return parser.parse_args()


def _count_jsonl(path: Path) -> int:
    count = 0
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.strip():
                count += 1
    return count


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_dataset(path: Path) -> tuple[int, list[str]]:
    """Reject explicit review/rejected records before writing model metadata."""
    records = 0
    violations: list[str] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            records += 1
            try:
                row = json.loads(raw)
            except json.JSONDecodeError:
                violations.append(f"line {line_number}: invalid JSON")
                continue
            if not isinstance(row, dict):
                violations.append(f"line {line_number}: record is not an object")
                continue
            if row.get("quality_status") not in (None, "accepted"):
                violations.append(f"line {line_number}: quality_status={row.get('quality_status')!r}")
            if row.get("provenance_status") == "review":
                violations.append(f"line {line_number}: provenance_status=review")
            if row.get("decision") in {"drop", "reject", "rejected"}:
                violations.append(f"line {line_number}: rejected decision")
    return records, violations


def main() -> None:
    args = parse_args()
    dataset_path = Path(args.dataset)
    if not dataset_path.exists():
        print(f"[StubTrain] Missing dataset: {dataset_path}", file=sys.stderr)
        raise SystemExit(1)
    dataset_records, violations = _validate_dataset(dataset_path)
    if violations:
        print(
            "[StubTrain] Refusing review/rejected dataset records: "
            + "; ".join(violations[:5]),
            file=sys.stderr,
        )
        raise SystemExit(2)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "model_id": args.model_id,
        "dataset_path": str(dataset_path),
        "dataset_records": dataset_records,
        "dataset_sha256": _hash_file(dataset_path),
        "note": "Stub training output (no weights).",
    }
    meta_path = output_dir / "train_stub.json"
    meta_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[StubTrain] Wrote metadata: {meta_path}")


if __name__ == "__main__":
    main()
