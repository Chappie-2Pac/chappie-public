#!/usr/bin/env python3
"""
Remove completed pipeline runs (safe by default).
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path
from typing import Optional, Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cleanup completed pipeline runs")
    parser.add_argument(
        "--root",
        default="storage/pipelines",
        help="Pipeline workspace root (default: storage/pipelines)",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Actually delete completed runs",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be deleted (default if --confirm not set)",
    )
    parser.add_argument(
        "--keep-last",
        type=int,
        default=0,
        help="Keep newest N completed runs (default: 0)",
    )
    parser.add_argument(
        "--min-age-hours",
        type=float,
        default=0.0,
        help="Only delete runs older than this many hours (default: 0)",
    )
    parser.add_argument(
        "--max-delete",
        type=int,
        default=0,
        help="Limit number of deletions (default: 0 = no limit)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print skip reasons",
    )
    return parser.parse_args()


def _read_json(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _pending_resume_run_id() -> Optional[str]:
    state_path = Path("storage") / "session_state.json"
    if not state_path.exists():
        return None
    payload = _read_json(state_path)
    if not isinstance(payload, dict):
        return None
    entry = payload.get("resume")
    if not isinstance(entry, dict):
        return None
    if not entry.get("pending"):
        return None
    run_id = entry.get("run_id")
    if not run_id:
        return None
    return str(run_id)


def _is_completed_run(run_dir: Path) -> Tuple[bool, str]:
    manifest_path = run_dir / "pipeline_manifest.json"
    if not manifest_path.exists():
        return False, "missing_manifest"
    manifest = _read_json(manifest_path)
    if not isinstance(manifest, dict):
        return False, "bad_manifest"
    if str(manifest.get("state") or "").lower() != "completed":
        return False, "manifest_not_completed"

    summary_path = run_dir / "pipeline_summary.json"
    if not summary_path.exists():
        return False, "missing_summary"
    summary = _read_json(summary_path)
    if not isinstance(summary, dict):
        return False, "bad_summary"
    if str(summary.get("state") or "").lower() != "completed":
        return False, "summary_not_completed"
    if summary.get("failed_step") or summary.get("error") or summary.get("error_id"):
        return False, "summary_has_error"

    status_path = run_dir / "pipeline_status.json"
    if status_path.exists():
        status = _read_json(status_path)
        if isinstance(status, dict) and str(status.get("state") or "").lower() != "completed":
            return False, "status_not_completed"

    return True, "ok"


def _eligible_by_age(run_dir: Path, min_age_hours: float) -> bool:
    if min_age_hours <= 0:
        return True
    threshold = time.time() - (min_age_hours * 3600.0)
    try:
        return run_dir.stat().st_mtime <= threshold
    except OSError:
        return False


def _safe_delete(path: Path, root: Path) -> None:
    resolved_root = root.resolve()
    resolved_path = path.resolve()
    if resolved_root == resolved_path:
        raise RuntimeError("Refusing to delete pipeline root.")
    if resolved_root not in resolved_path.parents:
        raise RuntimeError(f"Refusing to delete outside root: {resolved_path}")
    shutil.rmtree(resolved_path)


def main() -> int:
    args = parse_args()
    root = Path(args.root).expanduser()
    if not root.exists():
        print(f"[Cleanup] Missing root: {root}")
        return 1
    dry_run = args.dry_run or not args.confirm

    pending_run_id = _pending_resume_run_id()
    candidates = []
    skipped = 0
    for run_dir in sorted(root.iterdir()):
        if not run_dir.is_dir():
            continue
        if pending_run_id and run_dir.name == pending_run_id:
            if args.verbose:
                print(f"[Skip] {run_dir.name}: pending_resume")
            skipped += 1
            continue
        ok, reason = _is_completed_run(run_dir)
        if not ok:
            if args.verbose:
                print(f"[Skip] {run_dir.name}: {reason}")
            skipped += 1
            continue
        if not _eligible_by_age(run_dir, args.min_age_hours):
            if args.verbose:
                print(f"[Skip] {run_dir.name}: too_recent")
            skipped += 1
            continue
        candidates.append(run_dir)

    if args.keep_last > 0 and candidates:
        candidates = sorted(candidates, key=lambda item: item.stat().st_mtime)
        keep = candidates[-args.keep_last :]
        keep_ids = {item.name for item in keep}
        candidates = [item for item in candidates if item.name not in keep_ids]

    if args.max_delete > 0:
        candidates = candidates[: args.max_delete]

    if not candidates:
        print("[Cleanup] No completed runs eligible for deletion.")
        return 0

    print(f"[Cleanup] Candidates: {len(candidates)} (skipped: {skipped})")
    for run_dir in candidates:
        action = "would delete" if dry_run else "delete"
        print(f"[Cleanup] {action}: {run_dir}")

    if dry_run:
        print("[Cleanup] Dry-run only. Use --confirm to delete.")
        return 0

    for run_dir in candidates:
        _safe_delete(run_dir, root)
    print(f"[Cleanup] Deleted runs: {len(candidates)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
