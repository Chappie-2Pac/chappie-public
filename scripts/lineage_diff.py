#!/usr/bin/env python3
"""
Diff dataset_version.json between two pipeline runs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


DATASET_DIFF_MAX_RECORDS = 100_000


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_version_path(
    *,
    dataset_version: Optional[str],
    workspace: Optional[str],
    run_id: Optional[str],
) -> Path:
    if dataset_version:
        path = Path(dataset_version).expanduser()
        if not path.exists():
            raise FileNotFoundError(path)
        return path
    if workspace:
        base = Path(workspace).expanduser()
        path = base / "dataset_version.json"
        if not path.exists():
            raise FileNotFoundError(path)
        return path
    if run_id:
        base = Path("storage") / "pipelines" / run_id
        path = base / "dataset_version.json"
        if not path.exists():
            raise FileNotFoundError(path)
        return path
    raise ValueError("Missing dataset_version path, workspace, or run_id.")


def _hash_jsonl_lines(path: Path, max_records: int) -> Tuple[Set[str], bool]:
    hashes: Set[str] = set()
    limited = False
    count = 0
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            count += 1
            if count > max_records:
                limited = True
                break
            digest = hashlib.sha256(line.encode("utf-8")).hexdigest()
            hashes.add(digest)
    return hashes, limited


def _diff_datasets(previous: Path, current: Path, max_records: int) -> Dict[str, Any]:
    prev_hashes, prev_limited = _hash_jsonl_lines(previous, max_records)
    curr_hashes, curr_limited = _hash_jsonl_lines(current, max_records)
    return {
        "added": len(curr_hashes - prev_hashes),
        "removed": len(prev_hashes - curr_hashes),
        "unchanged": len(curr_hashes & prev_hashes),
        "diff_basis": "line_hash",
        "sample_limit": max_records,
        "sampled_previous": len(prev_hashes),
        "sampled_current": len(curr_hashes),
        "limited": prev_limited or curr_limited,
    }


def _normalize_value(value: Any) -> Any:
    if isinstance(value, list):
        return sorted(str(item) for item in value)
    if isinstance(value, dict):
        return {str(key): _normalize_value(val) for key, val in value.items()}
    return value


def _diff_lineage(lineage_a: Dict[str, Any], lineage_b: Dict[str, Any]) -> List[Dict[str, Any]]:
    diffs: List[Dict[str, Any]] = []
    keys = set(lineage_a.keys()) | set(lineage_b.keys())
    for key in sorted(keys):
        a_val = _normalize_value(lineage_a.get(key))
        b_val = _normalize_value(lineage_b.get(key))
        if a_val != b_val:
            diffs.append({"key": key, "a": a_val, "b": b_val})
    return diffs


def _summarize(payload: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "run_id": payload.get("run_id"),
        "created_at": payload.get("created_at"),
        "dataset_path": payload.get("dataset_path"),
        "dataset_records": payload.get("dataset_records"),
        "dataset_bytes": payload.get("dataset_bytes"),
        "dataset_sha256": payload.get("dataset_sha256"),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Diff dataset_version.json between runs")
    parser.add_argument("--dataset-version-a", help="Path to dataset_version.json (A)")
    parser.add_argument("--dataset-version-b", help="Path to dataset_version.json (B)")
    parser.add_argument("--workspace-a", help="Pipeline workspace A")
    parser.add_argument("--workspace-b", help="Pipeline workspace B")
    parser.add_argument("--run-id-a", help="Pipeline run id A (storage/pipelines/<run_id>)")
    parser.add_argument("--run-id-b", help="Pipeline run id B (storage/pipelines/<run_id>)")
    parser.add_argument(
        "--sample-limit",
        type=int,
        default=DATASET_DIFF_MAX_RECORDS,
        help=f"Max JSONL records to hash (default: {DATASET_DIFF_MAX_RECORDS}).",
    )
    parser.add_argument("--out", help="Write diff report JSON to this path.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if dataset hashes or diff counts differ.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    path_a = _resolve_version_path(
        dataset_version=args.dataset_version_a,
        workspace=args.workspace_a,
        run_id=args.run_id_a,
    )
    path_b = _resolve_version_path(
        dataset_version=args.dataset_version_b,
        workspace=args.workspace_b,
        run_id=args.run_id_b,
    )
    payload_a = _load_json(path_a)
    payload_b = _load_json(path_b)

    summary_a = _summarize(payload_a)
    summary_b = _summarize(payload_b)
    lineage_a = payload_a.get("lineage") or {}
    lineage_b = payload_b.get("lineage") or {}
    lineage_diffs = _diff_lineage(lineage_a, lineage_b)

    dataset_diff = None
    dataset_path_a = payload_a.get("dataset_path")
    dataset_path_b = payload_b.get("dataset_path")
    if dataset_path_a and dataset_path_b:
        path_a_ds = Path(str(dataset_path_a))
        path_b_ds = Path(str(dataset_path_b))
        if path_a_ds.exists() and path_b_ds.exists():
            dataset_diff = _diff_datasets(path_a_ds, path_b_ds, args.sample_limit)

    report = {
        "dataset_version_a": str(path_a),
        "dataset_version_b": str(path_b),
        "summary_a": summary_a,
        "summary_b": summary_b,
        "dataset_diff": dataset_diff,
        "lineage_diffs": lineage_diffs,
    }

    print("== Dataset Lineage Diff ==")
    print(f"A: {path_a}")
    print(f"B: {path_b}")
    print(f"sha256: {summary_a.get('dataset_sha256')} -> {summary_b.get('dataset_sha256')}")
    print(f"records: {summary_a.get('dataset_records')} -> {summary_b.get('dataset_records')}")
    print(f"bytes: {summary_a.get('dataset_bytes')} -> {summary_b.get('dataset_bytes')}")
    if dataset_diff:
        print(
            "diff: "
            f"added={dataset_diff.get('added')} "
            f"removed={dataset_diff.get('removed')} "
            f"unchanged={dataset_diff.get('unchanged')} "
            f"limited={dataset_diff.get('limited')}"
        )
    if lineage_diffs:
        print(f"lineage changes: {len(lineage_diffs)}")
        for entry in lineage_diffs[:8]:
            print(f"- {entry.get('key')}")
        if len(lineage_diffs) > 8:
            print("  ...")

    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")
        print(f"[LineageDiff] Wrote report: {out_path}")

    if args.strict:
        sha_a = summary_a.get("dataset_sha256")
        sha_b = summary_b.get("dataset_sha256")
        if sha_a and sha_b and sha_a != sha_b:
            return 1
        if dataset_diff and (dataset_diff.get("added") or dataset_diff.get("removed")):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
