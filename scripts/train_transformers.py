#!/usr/bin/env python3
"""
Minimal transformers backend wiring.
Falls back to stub training when dependencies are missing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Optional


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Transformers training backend (stub)")
    parser.add_argument("--dataset", required=True, help="JSONL dataset path")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--model-id", default="transformers-stub", help="Model id label")
    parser.add_argument("--dry-run", action="store_true", help="Only validate dependencies")
    return parser.parse_args()


def _write_meta(output_dir: Path, payload: Dict[str, object]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    meta_path = output_dir / "train_transformers_stub.json"
    meta_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"[TransformersTrain] Wrote metadata: {meta_path}")


def _deps_available() -> bool:
    try:
        import transformers  # noqa: F401
        import datasets  # noqa: F401
    except Exception:
        return False
    return True


def _run_stub(dataset_path: Path, output_dir: Path, model_id: str, reason: str) -> None:
    payload = {
        "model_id": model_id,
        "dataset_path": str(dataset_path),
        "status": "stub",
        "reason": reason,
    }
    _write_meta(output_dir, payload)


def main() -> int:
    args = parse_args()
    dataset_path = Path(args.dataset)
    if not dataset_path.exists():
        print(f"[TransformersTrain] Missing dataset: {dataset_path}", file=sys.stderr)
        return 1
    output_dir = Path(args.output_dir)
    deps_ok = _deps_available()

    if args.dry_run:
        status = "dry_run_ok" if deps_ok else "dry_run_missing_deps"
        payload = {
            "model_id": args.model_id,
            "dataset_path": str(dataset_path),
            "status": status,
        }
        _write_meta(output_dir, payload)
        return 0

    if not deps_ok:
        _run_stub(dataset_path, output_dir, args.model_id, "missing_dependencies")
        return 0

    _run_stub(dataset_path, output_dir, args.model_id, "transformers_backend_not_implemented")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
