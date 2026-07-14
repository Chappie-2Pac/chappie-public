#!/usr/bin/env python3
"""
Seed a pipeline run from pre-built training-ready units JSONL.
Creates a pipeline workspace, copies units to training_ready_units.jsonl,
then runs quality/evaluate/train steps to register outputs.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _make_run_id() -> str:
    timestamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    return f"{timestamp}_{uuid.uuid4().hex[:8]}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run pipeline from training-ready units")
    parser.add_argument("--units", required=True, help="Path to training_ready_units.jsonl")
    parser.add_argument("--run-id", help="Pipeline run id (default: generated)")
    parser.add_argument("--task", default="Units Pipeline", help="Pipeline task label")
    parser.add_argument(
        "--workspace-root",
        help="Pipeline workspace root (default: storage/pipelines)",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing workspace")
    parser.add_argument("--no-quality", action="store_true", help="Skip quality gate")
    parser.add_argument("--no-evaluate", action="store_true", help="Skip evaluation")
    parser.add_argument("--quality-min-chars", type=int, help="Override quality min chars")
    parser.add_argument("--quality-max-chars", type=int, help="Override quality max chars")
    parser.add_argument("--train-real", action="store_true", help="Use real training script")
    parser.add_argument("--train-script", help="Override training script path")
    parser.add_argument("--train-model-id", help="Training model id")
    parser.add_argument("--train-output-dir", help="Training output dir")
    parser.add_argument("--train-arg", action="append", help="Extra train arg (repeatable)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    units_path = Path(args.units).expanduser()
    if not units_path.exists():
        raise FileNotFoundError(units_path)

    run_id = args.run_id or _make_run_id()
    workspace_root = Path(args.workspace_root).expanduser() if args.workspace_root else ROOT / "storage" / "pipelines"
    workspace = workspace_root / run_id

    if workspace.exists():
        if not args.force:
            raise SystemExit(f"Workspace already exists: {workspace}")
        shutil.rmtree(workspace)

    workspace.mkdir(parents=True, exist_ok=True)
    dest_units = workspace / "training_ready_units.jsonl"
    shutil.copy2(units_path, dest_units)

    start_at = "quality"
    if args.no_quality:
        start_at = "evaluate" if not args.no_evaluate else "train"

    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "run_chappie.py"),
        "--mode",
        "llm-pipeline",
        "--pipeline-task",
        args.task,
        "--pipeline-run-id",
        run_id,
        "--pipeline-start-at",
        start_at,
        "--pipeline-lite",
    ]
    if args.workspace_root:
        cmd.extend(["--pipeline-workspace-root", str(workspace_root)])
    if not args.no_quality:
        cmd.append("--pipeline-quality")
        if args.quality_min_chars is not None:
            cmd.extend(["--pipeline-quality-min-chars", str(args.quality_min_chars)])
        if args.quality_max_chars is not None:
            cmd.extend(["--pipeline-quality-max-chars", str(args.quality_max_chars)])
    if not args.no_evaluate:
        cmd.append("--pipeline-evaluate")
    if args.train_script:
        cmd.extend(["--pipeline-train-script", args.train_script])
    elif args.train_real:
        cmd.append("--pipeline-train-real")
    else:
        cmd.append("--pipeline-train-stub")
    if args.train_model_id:
        cmd.extend(["--pipeline-train-model-id", args.train_model_id])
    if args.train_output_dir:
        cmd.extend(["--pipeline-train-output-dir", args.train_output_dir])
    if args.train_arg:
        for item in args.train_arg:
            cmd.extend(["--pipeline-train-arg", item])

    subprocess.run(cmd, check=True)
    print(f"[UnitsPipeline] Completed run_id={run_id}")


if __name__ == "__main__":
    main()
