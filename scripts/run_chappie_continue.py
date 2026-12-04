#!/usr/bin/env python3
"""
Resume the last pending Chappie run from session_state.json.
"""

from __future__ import annotations

import argparse
import sys
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.benchmark import BenchmarkRunner
from chappie_core.error_reporting import ErrorPolicy, ErrorReporter
from chappie_core.recovery import RecoveryManager
from chappie_core.settings_store import SETTINGS_PATH, load_settings
from chappie_core.session_state import get_resume_entry, update_resume_status
from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec


def _gpu_available(*, llama_binary: Optional[str] = None) -> bool:
    """Check the host GPU; a CPU-only llama.cpp binary is not a GPU proof."""
    if shutil.which("nvidia-smi"):
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                check=False,
                capture_output=True,
                text=True,
            )
        except Exception:
            return False
        if (result.stdout or "").strip():
            return True
    return False


def _apply_overrides(spec: PipelineSpec, overrides: Dict[str, Any]) -> Dict[str, Any]:
    applied: Dict[str, Any] = {}
    for key, value in overrides.items():
        if key == "teach_llm_max_new_tokens":
            try:
                spec.teach_llm_max_new_tokens = int(value)
            except (TypeError, ValueError):
                continue
            applied[key] = spec.teach_llm_max_new_tokens
        elif key == "teach_llm_threads":
            try:
                spec.teach_llm_threads = int(value)
            except (TypeError, ValueError):
                continue
            applied[key] = spec.teach_llm_threads
        elif key == "transcribe_max_chars":
            try:
                spec.transcribe_max_chars = int(value)
            except (TypeError, ValueError):
                continue
            applied[key] = spec.transcribe_max_chars
    return applied


def _build_error_policy(settings: Dict[str, Any]) -> ErrorPolicy:
    raw = settings.get("error_policy") or {}
    action = str(raw.get("action", "record_only") or "record_only").strip().lower()
    try:
        max_retries = int(raw.get("max_retries", 0) or 0)
    except (TypeError, ValueError):
        max_retries = 0
    retry_steps_raw = raw.get("retry_steps") or []
    retry_steps = [str(item).strip() for item in retry_steps_raw if str(item).strip()]
    try:
        backoff_seconds = float(raw.get("retry_backoff_seconds", 2.0) or 2.0)
    except (TypeError, ValueError):
        backoff_seconds = 2.0
    try:
        backoff_multiplier = float(raw.get("retry_backoff_multiplier", 1.5) or 1.5)
    except (TypeError, ValueError):
        backoff_multiplier = 1.5
    try:
        gpu_overload_limit = int(raw.get("gpu_overload_limit", 3) or 3)
    except (TypeError, ValueError):
        gpu_overload_limit = 3
    return ErrorPolicy(
        name=str(raw.get("name", "default") or "default"),
        action=action,
        max_retries=max(0, max_retries),
        gpu_overload_limit=max(1, gpu_overload_limit),
        retry_steps=retry_steps or ["search", "download"],
        retry_backoff_seconds=max(0.1, backoff_seconds),
        retry_backoff_multiplier=max(1.0, backoff_multiplier),
    )


def _deserialize_pipeline_spec(raw: Dict[str, Any]) -> PipelineSpec:
    data = dict(raw)
    path_fields = {
        "curator_root",
        "workspace_root",
        "qb_download_dir",
        "inbox_dir",
        "allowlist_file",
        "denylist_file",
        "training_script",
        "training_output_dir",
        "chunk_tokenizer_json",
        "teaching_gold_path",
        "teaching_gold_manual_review_path",
    }
    for key in path_fields:
        value = data.get(key)
        if value:
            data[key] = Path(value)
    spec = PipelineSpec(**data)
    spec.resume = True
    return spec


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Resume the last pending Chappie pipeline run"
    )
    parser.add_argument(
        "--allow-cpu",
        action="store_true",
        help="Allow resuming CPU-bound steps when no GPU is available",
    )
    args = parser.parse_args(argv)
    entry = get_resume_entry()
    if not entry or not entry.get("pending"):
        print("[Continue] No pending run found.")
        return 0

    mode = entry.get("mode")
    if mode != "llm-pipeline":
        print(f"[Continue] Unsupported resume mode: {mode}")
        return 1

    spec_data = entry.get("spec")
    if not isinstance(spec_data, dict):
        print("[Continue] Missing pipeline spec in session state.")
        return 1

    spec = _deserialize_pipeline_spec(spec_data)
    workspace = entry.get("workspace")
    run_id = entry.get("run_id")
    allow_cpu = args.allow_cpu or "--allow-cpu" in (entry.get("args") or [])
    if workspace:
        workspace_path = Path(str(workspace)).expanduser()
        if not spec.run_id:
            spec.run_id = workspace_path.name
        spec.workspace_root = workspace_path.parent
    elif run_id and not spec.run_id:
        spec.run_id = str(run_id)
    if spec.transcribe_enabled:
        if spec.transcribe_device == "cpu" and not allow_cpu:
            print("[Continue] Transcribe device is cpu. Aborting (GPU required).")
            return 1
        if spec.transcribe_device == "auto" and not allow_cpu:
            spec.transcribe_device = "cuda"
    if spec.teach_llm_enabled and spec.teach_llm_provider == "transformers":
        device = (spec.teach_llm_device or "auto").strip().lower()
        if device == "cpu" and not allow_cpu:
            print("[Continue] Teach-LLM device is cpu. Aborting (GPU required).")
            return 1
        if device == "auto" and not allow_cpu:
            spec.teach_llm_device = "cuda"
    llama_binary = (
        spec.teach_llm_llama_binary if spec.teach_llm_provider == "llama_cpp" else None
    )
    if not allow_cpu and not _gpu_available(llama_binary=llama_binary):
        print("[Continue] GPU not available. Aborting resume.")
        return 1
    settings = load_settings(SETTINGS_PATH)
    error_policy = _build_error_policy(settings)
    recovery_manager = RecoveryManager(gpu_overload_limit=error_policy.gpu_overload_limit)
    spec.recovery_manager = recovery_manager
    spec.error_reporter = ErrorReporter(policy=error_policy)
    recommendation = BenchmarkRunner(recovery_manager.state).recommend_for_pipeline()
    if recommendation.overrides:
        applied = _apply_overrides(spec, recommendation.overrides)
        if applied:
            spec.benchmark_overrides = applied
    pipeline = DataCurationPipeline(spec)
    if spec.resume and not pipeline.manifest_path.exists():
        print("[Continue] Manifest missing. Starting a fresh run.")
        spec.resume = False
        pipeline.spec.resume = False
    steps = pipeline._resolve_steps()
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    pipeline.downloads_dir.mkdir(parents=True, exist_ok=True)
    if not pipeline.manifest_path.exists():
        pipeline._write_manifest(state="pending", steps_requested=steps)
    try:
        pipeline.run()
    except KeyboardInterrupt:
        update_resume_status(pending=True, status="interrupted")
        print("[Continue] Resume interrupted.")
        return 130
    except Exception as exc:
        update_resume_status(pending=True, status="failed")
        print(f"[Continue] Resume failed: {exc}")
        return 1
    update_resume_status(pending=False, status="completed")
    print("[Continue] Resume completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
