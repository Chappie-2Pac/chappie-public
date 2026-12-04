#!/usr/bin/env python3
"""
Collect audit-ready run artifacts into a bundle directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PIPELINES = ROOT / "storage" / "pipelines"
DEFAULT_BUNDLES = ROOT / "storage" / "audit_bundles"

REPORT_FILES = [
    "pipeline_summary.json",
    "pipeline_status.json",
    "pipeline_events.jsonl",
    "session_state.json",
    "pipeline_manifest.json",
    "dataset_manifest.json",
    "dataset_version.json",
    "scan_filter_report.json",
    "quality_report.json",
    "pipeline_quality_report.json",
    "eval_report.json",
    "subtitle_audit.jsonl",
    "subtitle_missing.jsonl",
    "extract_errors.jsonl",
    "human_log.txt",
]

SUMMARY_OUTPUT_KEYS = {
    "download_manifest",
    "scan_filter_report",
    "scan_index",
    "dataset_manifest",
    "dataset_version",
    "subtitle_audit",
    "subtitle_missing",
    "extract_errors",
    "quality_report",
    "pipeline_quality_report",
    "eval_report",
    "training_report",
    "training_export",
}


def _sha256(path: Path) -> str:
    sha256 = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def _read_summary(path: Path) -> Optional[Dict[str, object]]:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if isinstance(payload, dict):
        return payload
    return None


def _resolve_workspace(run_id: Optional[str], workspace: Optional[str]) -> Path:
    if workspace:
        return Path(workspace).expanduser()
    if not run_id:
        raise SystemExit("Provide --run-id or --workspace.")
    return DEFAULT_PIPELINES / run_id


def _default_output_dir(run_id: Optional[str], workspace: Path) -> Path:
    if run_id:
        return DEFAULT_BUNDLES / run_id
    name = workspace.name or "bundle"
    return DEFAULT_BUNDLES / name


def _collect_report_paths(workspace: Path) -> List[Path]:
    paths = []
    for name in REPORT_FILES:
        candidate = workspace / name
        if candidate.exists():
            paths.append(candidate)
    summary = _read_summary(workspace / "pipeline_summary.json")
    if summary:
        outputs = summary.get("outputs") or {}
        if isinstance(outputs, dict):
            for key, value in outputs.items():
                if key not in SUMMARY_OUTPUT_KEYS:
                    continue
                path = Path(str(value))
                if path.exists():
                    paths.append(path)
    unique: List[Path] = []
    seen = set()
    for path in paths:
        resolved = str(path.resolve())
        if resolved in seen:
            continue
        seen.add(resolved)
        unique.append(path)
    return unique


def _resolve_bundle_path(path: Path, workspace: Path, output_dir: Path) -> Path:
    try:
        rel = path.resolve().relative_to(ROOT.resolve())
        return output_dir / rel
    except Exception:
        try:
            rel = path.resolve().relative_to(workspace.resolve())
            return output_dir / rel
        except Exception:
            safe = "_".join(path.parts[-3:]) if len(path.parts) >= 3 else path.name
            return output_dir / "external" / safe


def _copy_paths(
    *,
    workspace: Path,
    output_dir: Path,
    max_bytes: int,
    include_large: bool,
) -> Tuple[List[Dict[str, object]], List[Dict[str, object]]]:
    copied: List[Dict[str, object]] = []
    skipped: List[Dict[str, object]] = []
    for path in _collect_report_paths(workspace):
        if not path.exists() or not path.is_file():
            skipped.append({"path": str(path), "reason": "missing"})
            continue
        size = path.stat().st_size
        if max_bytes > 0 and size > max_bytes and not include_large:
            skipped.append({"path": str(path), "reason": "too_large", "bytes": size})
            continue
        dest = _resolve_bundle_path(path, workspace, output_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(path.read_bytes())
        copied.append(
            {
                "path": str(path),
                "bundle_path": str(dest),
                "bytes": size,
                "sha256": _sha256(dest),
            }
        )
    return copied, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an audit bundle for a pipeline run.")
    parser.add_argument("--run-id", help="Pipeline run id (storage/pipelines/<run-id>).")
    parser.add_argument("--workspace", help="Explicit pipeline workspace path.")
    parser.add_argument("--output-dir", help="Bundle output directory.")
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=50 * 1024 * 1024,
        help="Skip files larger than this (bytes). Use 0 to disable.",
    )
    parser.add_argument(
        "--include-large",
        action="store_true",
        help="Include files larger than --max-bytes.",
    )
    args = parser.parse_args()

    workspace = _resolve_workspace(args.run_id, args.workspace)
    if not workspace.exists():
        raise SystemExit(f"Workspace not found: {workspace}")
    output_dir = (
        Path(args.output_dir).expanduser()
        if args.output_dir
        else _default_output_dir(args.run_id, workspace)
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    copied, skipped = _copy_paths(
        workspace=workspace,
        output_dir=output_dir,
        max_bytes=max(0, int(args.max_bytes)),
        include_large=bool(args.include_large),
    )
    summary = _read_summary(workspace / "pipeline_summary.json") or {}
    dataset_version_path = workspace / "dataset_version.json"
    dataset_version = _read_summary(dataset_version_path)
    dataset_info = None
    if dataset_version_path.exists():
        dataset_info = {
            "path": str(dataset_version_path),
            "lineage_id": dataset_version.get("lineage_id") if dataset_version else None,
        }
    manifest = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "run_id": args.run_id,
        "workspace": str(workspace),
        "output_dir": str(output_dir),
        "copied": copied,
        "skipped": skipped,
        "dataset_version": dataset_info,
        "quality_gate": summary.get("quality_gate") if summary else None,
        "coverage": summary.get("coverage") if summary else None,
        "evaluation": summary.get("evaluation") if summary else None,
        "dataset_lineage": summary.get("dataset_lineage") if summary else None,
    }
    manifest_path = output_dir / "bundle_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"[AuditBundle] Copied {len(copied)} files (skipped: {len(skipped)}).")
    print(f"[AuditBundle] Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
