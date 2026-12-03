#!/usr/bin/env python3
"""
Chappie Core – Runtime Entry Point

Starts Chappie in CLI mode.
Later extensible to:
- daemon mode
- voice mode
- workflow mode
"""

import sys
import argparse
import io
import json
import os
import uuid
import time
import shutil
import threading
from dataclasses import asdict
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple
import subprocess

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.core import ChappieCore
from chappie_core.config import ChappieConfig
from chappie_core.constraints import ConstraintKernel
from chappie_core.lifecycle import LifecycleManager
from chappie_core.benchmark import BenchmarkRunner
from chappie_core.model_manager import ModelDownloadSpec, download_model
from chappie_core.error_reporting import ErrorContext, ErrorPolicy, ErrorReporter
from chappie_core.log_router import LogRouter, compose_event_callbacks
from chappie_core.access_guard_ca import AccessGuardCA, CertRequest, build_usage_callback
from chappie_core.logging_utils import configure_logging
from chappie_core.profiles import apply_profile
from chappie_core.recovery import CapsuleStore, CoreCapsule, RecoveryManager, is_gpu_overload_error
from chappie_core.access_guard import ensure_access_guard
from chappie_core.config_loader import load_config
from chappie_core.dataset_explorer import resolve_workspaces
from chappie_core.network_policy import load_network_policy
from chappie_core.module_integrity import ModuleIntegrityManager
from chappie_core.llm_interface import LLMInterfacePipeline
from chappie_core.llm_status import inspect_llm_runtime
from chappie_core.settings_store import (
    SETTINGS_PATH,
    get_search_module,
    get_pipeline_defaults,
    get_pipeline_presets,
    get_workflow_defaults,
    load_settings,
    normalize_language,
    save_settings,
)
from chappie_core.session_state import (
    set_resume_entry,
    update_resume_progress,
    update_resume_status,
)
from chappie_core.interface_manager import InterfaceContext, InterfaceManager
from chappie_core.training_adapter import resolve_engine
from chappie_core.tool_resolution import resolve_tool
from interfaces.cli import ChappieCLI
from interfaces.llm_factory import build_llm
from interfaces.llm_booster import run_booster, _format_context
from interfaces.llm_tool_runner import LLMToolRunner
from interfaces.llm_tools import build_default_tool_router
from interfaces.ui_theme import format_progress_bar, spinner_frame
from interfaces.layers.dataset_explorer import DatasetExplorerLayer
from interfaces.layers.pipeline_progress import PipelineProgressLayer
from interfaces.layers.sidebar import SidebarLayer
from interfaces.layers.status_bar import StatusBarLayer
from memory.memory_manager import MemoryManager
from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec
from workflows.rkc_curation import RKCCurationWorkflow
from workflows.workflow_base import WorkflowState


DEFAULT_RKC_EXTENSIONS = {
    ".md",
    ".txt",
    ".py",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".csv",
    ".tsv",
    ".rst",
    ".log",
    ".sql",
}
DEFAULT_RKC_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_CONFIG_PATH = Path("storage") / "config.json"
DEFAULT_LLM_PROVIDER_PATH = Path("storage") / "config.llm.provider"
DEFAULT_LLM_PROVIDER = "transformers"
AUTO_BATCH_BASE_BYTES = 2 * 1024 * 1024 * 1024
AUTO_BATCH_MIN_BATCHES = 2
AUTO_BATCH_MAX_BATCHES = 12
AUTO_BATCH_SKIP_DIRS = {
    ".git",
    ".cache",
    ".venv",
    "__pycache__",
    "node_modules",
}
DIAGNOSTICS_STATE_PATH = Path("storage") / "diagnostics_state.json"
DIAGNOSTICS_LOG_DIR = Path("storage") / "diagnostics"
LLM_DOCTOR_STATE_PATH = Path("storage") / "llm_doctor_state.json"
LLM_DOCTOR_LOG_DIR = Path("storage") / "llm_doctor"


def _normalize_append_option(argv: Sequence[str], option: str) -> List[str]:
    normalized: List[str] = []
    i = 0
    option_eq = f"{option}="
    while i < len(argv):
        token = argv[i]
        if token == option and i + 1 < len(argv):
            value = argv[i + 1]
            normalized.append(f"{option_eq}{value}")
            i += 2
            continue
        normalized.append(token)
        i += 1
    return normalized


def _validate_training_model_id(model_id: Optional[str]) -> None:
    if not model_id:
        return
    candidate = Path(model_id).expanduser()
    prefixes = ("/", "./", "../", "storage/", "models/")
    if candidate.exists():
        return
    if any(model_id.startswith(prefix) for prefix in prefixes):
        raise SystemExit(
            f"Training model id points to {candidate}. File not found; "
            "provide an existing model path or use a Hugging Face id (e.g., "
            "`mistralai/Mistral-7B-Instruct`)."
        )


def _resolve_local_tokenizer_for_config(
    config: ChappieConfig,
    configured_path: Optional[str],
    *,
    explicit: bool,
) -> Optional[Path]:
    """Resolve a local tokenizer without turning a pipeline run into a download.

    Settings created by older Chappie versions may point at a tokenizer
    directory that no longer exists.  If the configured LLM already points at
    a local model directory, its tokenizer is the only safe automatic repair.
    Explicit CLI paths are never replaced silently.
    """

    raw = str(configured_path or "").strip()
    if raw:
        candidate = Path(raw).expanduser()
        if candidate.is_file():
            return candidate.resolve()
    if explicit or not raw:
        return None

    model_ref = Path(str(config.llm.model_id or "")).expanduser()
    if model_ref.is_dir():
        tokenizer = model_ref / "tokenizer.json"
        if tokenizer.is_file():
            return tokenizer.resolve()

    if not model_ref.is_absolute():
        model_ref = ROOT / model_ref
    if model_ref.is_dir():
        tokenizer = model_ref / "tokenizer.json"
        if tokenizer.is_file():
            return tokenizer.resolve()

    return None


def _maybe_apply_jetson_profile(args: argparse.Namespace, config: ChappieConfig) -> ChappieConfig:
    if args.profile or getattr(args, "non_interactive", False) or os.environ.get(
        "CHAPPIE_NONINTERACTIVE"
    ) == "1":
        return config
    settings = load_settings(SETTINGS_PATH)
    profile = settings.get("profile")
    if profile:
        try:
            return apply_profile(config, profile)
        except Exception:
            return config
    if settings.get("jetson_prompted"):
        return config
    if not sys.stdin.isatty():
        return config

    response = input("Run Chappie on Jetson Orin Nano? [y/N]: ").strip().lower()
    settings["jetson_prompted"] = True
    if response in {"y", "yes"}:
        settings["profile"] = "jetson-orin-nano"
        save_settings(settings, SETTINGS_PATH)
        return apply_profile(config, "jetson-orin-nano")
    save_settings(settings, SETTINGS_PATH)
    return config


def _status_payload(config: ChappieConfig, settings: Dict[str, Any], last_error: str = "-") -> Dict[str, Any]:
    llm_runtime = inspect_llm_runtime(config)
    return {
        "llm_provider": config.llm.provider,
        "llm_device": config.llm.device,
        "llm_runtime_state": llm_runtime["state"],
        "llm_runtime_missing": llm_runtime["missing"],
        "ui_preset": settings.get("ui_preset", "-"),
        "last_error": last_error,
        "auto_boost": settings.get("auto_boost"),
    }


def _build_interface_manager(
    *,
    settings: Dict[str, Any],
    mode: str,
    args: Optional[argparse.Namespace] = None,
) -> Optional[InterfaceManager]:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        return None
    if mode not in {"cli", "llm-pipeline", "dataset-explorer"}:
        return None
    language = normalize_language(settings.get("language", "de"))
    sidebar_mode = str(
        getattr(args, "ui_sidebar_mode", None) or settings.get("ui_sidebar_mode", "inline")
    ).strip().lower()
    sidebar_state = (
        getattr(args, "ui_sidebar_state", None)
        or settings.get("ui_sidebar_state_path")
        or "storage/ui/sidebar_state.json"
    )
    refresh_seconds = getattr(args, "ui_sidebar_refresh", None)
    if refresh_seconds is None:
        try:
            refresh_seconds = float(settings.get("ui_sidebar_refresh_seconds", 2.0))
        except (TypeError, ValueError):
            refresh_seconds = 2.0
    refresh_seconds = max(0.2, float(refresh_seconds))
    sidebar_state_path = Path(str(sidebar_state)) if sidebar_state else None
    context = InterfaceContext(language=language, status_context=mode)
    manager = InterfaceManager(
        context=context,
        auto_render=(mode == "llm-pipeline"),
        sidebar_mode=sidebar_mode,
        sidebar_state_path=sidebar_state_path,
        sidebar_write_interval=refresh_seconds,
    )
    manager.push(StatusBarLayer())
    if mode == "llm-pipeline":
        manager.push(PipelineProgressLayer())
    manager.push(SidebarLayer(refresh_seconds=refresh_seconds))
    return manager


def _ensure_default_config(path: Path) -> Path:
    if path.exists():
        return path
    payload = {
        "llm": {
            "provider": DEFAULT_LLM_PROVIDER,
            "model_id": "mistralai/Mistral-7B-Instruct-v0.3",
            "quantization": "4bit",
        }
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _ensure_llm_provider_file(path: Path, default_provider: str) -> str:
    if path.exists():
        value = path.read_text(encoding="utf-8").strip()
        return value or default_provider
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{default_provider}\n", encoding="utf-8")
    return default_provider


def _maybe_override_llm_provider(config: ChappieConfig, provider: str) -> ChappieConfig:
    allowed = {"none", "transformers", "llama_cpp"}
    if provider not in allowed:
        print(f"[Config] Ignoring invalid provider in config.llm.provider: {provider}")
        return config
    if provider == config.llm.provider:
        return config
    return config.model_copy(update={"llm": config.llm.model_copy(update={"provider": provider})})


def _load_diagnostics_state(path: Path = DIAGNOSTICS_STATE_PATH) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    return payload


def _build_network_policy(settings: Dict[str, Any], log_router: LogRouter):
    cert_id = os.environ.get("CHAPPIE_ACCESS_CERT")
    usage_callback = build_usage_callback(settings, cert_id)
    return load_network_policy(
        settings,
        security_logger=log_router.log_security,
        usage_callback=usage_callback,
    )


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


def _resume_progress_callback(run_id: str):
    def _callback(event: Dict[str, Any]) -> None:
        if not run_id:
            return
        if event.get("run_id") != run_id:
            return
        event_type = str(event.get("event") or "")
        if event_type == "step_end":
            status = "completed"
        elif event_type == "step_skip":
            status = "skipped"
        elif event_type == "pipeline_error":
            status = "failed"
        else:
            return
        update_resume_progress(
            run_id=run_id,
            step=event.get("step"),
            index=event.get("step_index"),
            status=status,
        )

    return _callback


def _resolve_integrity_paths(settings: Dict[str, Any]) -> List[Path]:
    raw = settings.get("integrity_modules") or []
    paths: List[Path] = []
    for entry in raw:
        value = str(entry).strip()
        if not value:
            continue
        path = Path(value)
        if not path.is_absolute():
            path = ROOT / path
        paths.append(path.resolve())
    return paths


def _restore_from_capsule(settings: Dict[str, Any], path: Path, expected_hash: str) -> bool:
    restore_root = str(settings.get("integrity_restore_dir", "") or "").strip()
    candidates = []
    if restore_root:
        candidates.append(Path(restore_root))
    candidates.append(Path("storage") / "capsules_ram" / "modules")
    candidates.append(Path("storage") / "capsules" / "modules")
    for base in candidates:
        if not base.exists():
            continue
        try:
            rel = path.relative_to(ROOT)
        except ValueError:
            continue
        candidate = (base / rel).resolve()
        if candidate.exists():
            try:
                candidate.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(candidate, path)
                return True
            except Exception:
                return False
    return False


def _run_integrity_check(settings: Dict[str, Any], log_router: LogRouter) -> None:
    if not bool(settings.get("integrity_enabled", True)):
        return
    paths = _resolve_integrity_paths(settings)
    if not paths:
        return
    algo = str(settings.get("integrity_hash_algo", "sha256") or "sha256").lower()
    manager = ModuleIntegrityManager(
        hash_algorithm=algo,
        restore_callback=lambda path, expected: _restore_from_capsule(settings, path, expected),
    )
    if not manager.ledger_path.exists() and bool(settings.get("integrity_autobaseline", True)):
        manager.record_baseline(paths)
        log_router.log_security({"event": "integrity_baseline_created", "modules": [str(p) for p in paths]})
        return
    reports = manager.verify_modules(paths)
    fail_on_mismatch = bool(settings.get("integrity_fail_on_mismatch", False))
    for report in reports:
        if report.status == "mismatch":
            log_router.log_security(
                {
                    "event": "integrity_mismatch",
                    "path": str(report.path),
                    "expected": report.expected_hash,
                    "actual": report.actual_hash,
                    "restored": report.restored,
                }
            )
            if fail_on_mismatch:
                raise RuntimeError(f"Integrity check failed: {report.path}")


def _save_diagnostics_state(state: Dict[str, Any], path: Path = DIAGNOSTICS_STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=True, indent=2), encoding="utf-8")


def _should_run_diagnostics(state: Dict[str, Any]) -> bool:
    if not state.get("last_diagnostics"):
        return True
    if state.get("needs_diagnostics"):
        return True
    last_run = state.get("last_run") or {}
    if last_run.get("clean_exit") is False and last_run.get("activity"):
        return True
    return False


def _run_self_diagnostics(state: Dict[str, Any]) -> None:
    from scripts.diagnostics import collect_diagnostics, render_diagnostics

    started_at = datetime.now(timezone.utc)
    log_stamp = started_at.strftime("%Y%m%dT%H%M%SZ")
    log_path = DIAGNOSTICS_LOG_DIR / f"diagnostics_{log_stamp}.log"
    report_path = DIAGNOSTICS_LOG_DIR / f"diagnostics_{log_stamp}.json"
    DIAGNOSTICS_LOG_DIR.mkdir(parents=True, exist_ok=True)

    report = collect_diagnostics()
    report_path.write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")

    buffer = io.StringIO()
    with redirect_stdout(buffer):
        ok = render_diagnostics(report)
    output = buffer.getvalue()
    log_path.write_text(output, encoding="utf-8")

    state["last_diagnostics"] = {
        "timestamp": started_at.isoformat(),
        "status": "pass" if ok else "fail",
        "log_path": str(log_path),
        "report_path": str(report_path),
    }
    state["needs_diagnostics"] = not ok
    _save_diagnostics_state(state)

    print(output.strip())
    print(f"[Diagnostics] Saved log: {log_path}")


def _mark_run_start(state: Dict[str, Any], mode: str) -> None:
    state["last_run"] = {
        "start_time": datetime.now(timezone.utc).isoformat(),
        "end_time": None,
        "clean_exit": False,
        "exit_reason": None,
        "activity": False,
        "mode": mode,
        "exception": None,
    }
    _save_diagnostics_state(state)


def _mark_run_activity(state: Dict[str, Any]) -> None:
    last_run = state.get("last_run") or {}
    last_run["activity"] = True
    state["last_run"] = last_run
    _save_diagnostics_state(state)


def _mark_run_end(state: Dict[str, Any], *, reason: str, exception: Optional[str]) -> None:
    last_run = state.get("last_run") or {}
    last_run["end_time"] = datetime.now(timezone.utc).isoformat()
    last_run["exit_reason"] = reason
    last_run["exception"] = exception
    clean_exit = reason in {"completed", "user_interrupt", "shutdown"}
    last_run["clean_exit"] = clean_exit
    state["last_run"] = last_run
    if not clean_exit and last_run.get("activity"):
        state["needs_diagnostics"] = True
    _save_diagnostics_state(state)


def _load_llm_doctor_state(path: Path = LLM_DOCTOR_STATE_PATH) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    return payload


def _save_llm_doctor_state(state: Dict[str, Any], path: Path = LLM_DOCTOR_STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=True, indent=2), encoding="utf-8")


def _llm_config_signature(config: ChappieConfig) -> Dict[str, Any]:
    return {
        "provider": config.llm.provider,
        "model_id": config.llm.model_id,
        "model_path": config.llm.model_path,
        "quantization": config.llm.quantization,
        "device": config.llm.device,
        "torch_dtype": config.llm.torch_dtype,
        "max_gpu_memory_gb": config.llm.max_gpu_memory_gb,
    }


def _should_run_llm_doctor(
    state: Dict[str, Any],
    config: ChappieConfig,
    settings: Dict[str, Any],
) -> bool:
    if not settings.get("llm_doctor_on_start", True):
        return False
    if config.llm.provider == "none":
        return False
    last = state.get("last_llm_doctor") or {}
    signature = _llm_config_signature(config)
    if last.get("config_signature") != signature:
        return True
    if state.get("needs_llm_doctor"):
        return True
    if not last:
        return True
    return False


def _run_llm_doctor(
    config: ChappieConfig,
    state: Dict[str, Any],
    *,
    allow_remote_model: bool = False,
) -> None:
    started_at = datetime.now(timezone.utc)
    stamp = started_at.strftime("%Y%m%dT%H%M%SZ")
    log_path = LLM_DOCTOR_LOG_DIR / f"llm_doctor_{stamp}.log"
    report_path = LLM_DOCTOR_LOG_DIR / f"llm_doctor_{stamp}.json"
    LLM_DOCTOR_LOG_DIR.mkdir(parents=True, exist_ok=True)

    report: Dict[str, Any] = {
        "timestamp": started_at.isoformat(),
        "config_signature": _llm_config_signature(config),
        "status": "unknown",
        "error": None,
        "output": None,
        "duration_seconds": None,
        "gpu": {},
    }

    try:
        import torch

        report["gpu"]["cuda_available"] = bool(torch.cuda.is_available())
        if report["gpu"]["cuda_available"]:
            report["gpu"]["device_name"] = torch.cuda.get_device_name(0)
    except Exception:
        report["gpu"]["cuda_available"] = False

    if config.llm.provider == "transformers":
        model_path = Path(config.llm.model_id).expanduser()
        if model_path.is_absolute() and not model_path.exists():
            report["status"] = "fail"
            report["error"] = f"model_id path not found: {model_path}"
            report_path.write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")
            log_path.write_text(f"[LLM-Doctor] {report['error']}\n", encoding="utf-8")
            state["last_llm_doctor"] = report
            state["needs_llm_doctor"] = True
            _save_llm_doctor_state(state)
            return
        if not model_path.exists() and not allow_remote_model:
            report["status"] = "skipped"
            report["error"] = (
                "Startup LLM doctor will not download a remote model. "
                "Run the explicit llm-download mode first or enable "
                "llm_doctor_allow_download deliberately."
            )
            report_path.write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")
            log_path.write_text(f"[LLM-Doctor] {report['error']}\n", encoding="utf-8")
            state["last_llm_doctor"] = report
            state["needs_llm_doctor"] = False
            _save_llm_doctor_state(state)
            print(f"[LLM-Doctor] Status: {report['status']}")
            print(f"[LLM-Doctor] Log: {log_path}")
            return
    if config.llm.provider == "llama_cpp":
        if not config.llm.model_path:
            report["status"] = "fail"
            report["error"] = "llama_cpp requires llm.model_path"
            report_path.write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")
            log_path.write_text("[LLM-Doctor] llama_cpp requires llm.model_path\n", encoding="utf-8")
            state["last_llm_doctor"] = report
            state["needs_llm_doctor"] = True
            _save_llm_doctor_state(state)
            return

    start = time.monotonic()
    try:
        llm = build_llm(config)
        prompt = "Return ONLY the word OK."
        output = llm.generate(prompt, thinking_mode="fast", max_thinking_tokens=16, temperature=0.0)
        report["output"] = (output or "").strip()
        report["status"] = "pass"
    except Exception as exc:
        report["status"] = "fail"
        report["error"] = str(exc)
    report["duration_seconds"] = round(time.monotonic() - start, 2)

    report_path.write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")
    log_lines = [
        "== LLM Doctor ==",
        f"Status: {report['status']}",
        f"Duration: {report['duration_seconds']}s",
        f"Output: {report.get('output')}",
        f"Error: {report.get('error')}",
    ]
    log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    state["last_llm_doctor"] = report
    state["needs_llm_doctor"] = report["status"] != "pass"
    _save_llm_doctor_state(state)

    print(f"[LLM-Doctor] Status: {report['status']}")
    print(f"[LLM-Doctor] Log: {log_path}")


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    if argv is None:
        normalized_argv = list(sys.argv[1:])
    else:
        normalized_argv = list(argv)
        # Accept both the normal ``parse_args(["--mode", ...])`` form and
        # the historical caller form that includes a program name.
        if normalized_argv and not normalized_argv[0].startswith("-"):
            normalized_argv = normalized_argv[1:]
    normalized_argv = _normalize_append_option(normalized_argv, "--pipeline-train-arg")
    parser = argparse.ArgumentParser(description="Run Chappie Core")

    parser.add_argument(
        "--mode",
        choices=[
            "cli",
            "rkc",
            "rkc-artifacts",
            "llm-download",
            "llm-interface",
            "llm-front",
            "llm-pipeline",
            "audit-bundle",
            "dataset-explorer",
            "training-eval",
            "memory-stats",
            "memory-query",
            "workflow",
            "artifacts",
            "model-registry",
            "assistant-builder",
            "boost",
            "overview",
            "log-report",
            "access-guard-ca",
        ],
        default="cli",
        help="Execution mode (default: cli)",
    )
    parser.add_argument(
        "--allow-cpu",
        action="store_true",
        help="Allow CPU fallback when GPU is unavailable",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--no-run-settings",
        action="store_true",
        help="Skip run settings prompts for workflow/pipeline modes",
    )

    ui_group = parser.add_argument_group("UI")
    ui_group.add_argument(
        "--ui-sidebar-mode",
        choices=["inline", "sidecar", "off"],
        help="Sidebar display mode (inline, sidecar, off)",
    )
    ui_group.add_argument(
        "--ui-sidebar-state",
        help="Sidebar state path for sidecar mode",
    )
    ui_group.add_argument(
        "--ui-sidebar-refresh",
        type=float,
        help="Sidebar refresh interval in seconds",
    )

    live_group = parser.add_argument_group("Live status")
    live_group.add_argument(
        "--live-status",
        action="store_true",
        help="Show live status panel for pipeline/workflow runs",
    )
    live_group.add_argument(
        "--live-status-interval",
        type=float,
        help="Override live status refresh interval in seconds",
    )
    live_group.add_argument(
        "--live-status-samples",
        type=int,
        default=5,
        help="Benchmark samples for live refresh (default: 5)",
    )

    training_eval = parser.add_argument_group("Training eval")
    training_eval.add_argument(
        "--training-eval-report-a",
        help="Path to training_report.json (A).",
    )
    training_eval.add_argument(
        "--training-eval-report-b",
        help="Path to training_report.json (B).",
    )
    training_eval.add_argument(
        "--training-eval-eval-a",
        help="Path to eval_report.json (A).",
    )
    training_eval.add_argument(
        "--training-eval-eval-b",
        help="Path to eval_report.json (B).",
    )
    training_eval.add_argument(
        "--training-eval-workspace-a",
        help="Pipeline workspace A (auto-discover reports).",
    )
    training_eval.add_argument(
        "--training-eval-workspace-b",
        help="Pipeline workspace B (auto-discover reports).",
    )
    training_eval.add_argument(
        "--training-eval-allow-different-dataset",
        action="store_true",
        help="Allow different dataset hashes without failing.",
    )
    training_eval.add_argument(
        "--training-eval-max-avg-chars-delta",
        type=float,
        help="Allowed delta for avg_chars (default: 0).",
    )
    training_eval.add_argument(
        "--training-eval-max-avg-tokens-delta",
        type=float,
        help="Allowed delta for avg_tokens (default: 0).",
    )
    training_eval.add_argument(
        "--training-eval-max-records-delta",
        type=int,
        help="Allowed delta for record count (default: 0).",
    )
    training_eval.add_argument(
        "--training-eval-max-text-records-delta",
        type=int,
        help="Allowed delta for text_records count (default: 0).",
    )
    training_eval.add_argument(
        "--training-eval-out",
        help="Write diff report JSON to this path.",
    )
    training_eval.add_argument(
        "--training-eval-strict",
        action="store_true",
        help="Exit non-zero if any differences exceed thresholds.",
    )
    training_eval.add_argument(
        "--training-eval-no-strict",
        action="store_true",
        help="Do not exit non-zero on differences.",
    )

    audit_bundle = parser.add_argument_group("Audit bundle")
    audit_bundle.add_argument(
        "--audit-bundle-run-id",
        help="Pipeline run id to bundle (storage/pipelines/<run-id>).",
    )
    audit_bundle.add_argument(
        "--audit-bundle-workspace",
        help="Explicit pipeline workspace path to bundle.",
    )
    audit_bundle.add_argument(
        "--audit-bundle-output-dir",
        help="Bundle output directory (default: storage/audit_bundles/<run-id>).",
    )
    audit_bundle.add_argument(
        "--audit-bundle-max-bytes",
        type=int,
        help="Skip files larger than this (bytes).",
    )
    audit_bundle.add_argument(
        "--audit-bundle-include-large",
        action="store_true",
        help="Include files larger than --audit-bundle-max-bytes.",
    )

    dataset_explorer = parser.add_argument_group("Dataset explorer")
    dataset_explorer.add_argument(
        "--dataset-explorer-run-id",
        action="append",
        help="Pipeline run id (repeatable).",
    )
    dataset_explorer.add_argument(
        "--dataset-explorer-workspace",
        action="append",
        help="Pipeline workspace path (repeatable).",
    )
    dataset_explorer.add_argument(
        "--dataset-explorer-latest",
        type=int,
        default=0,
        help="Use N latest pipeline runs.",
    )
    dataset_explorer.add_argument(
        "--dataset-explorer-json",
        action="store_true",
        help="Output JSON.",
    )
    dataset_explorer.add_argument(
        "--dataset-explorer-out",
        help="Write output to file.",
    )

    rkc_group = parser.add_mutually_exclusive_group()
    rkc_group.add_argument(
        "--rkc",
        dest="rkc_enabled",
        action="store_true",
        help="Enable RKC curation",
    )
    rkc_group.add_argument(
        "--no-rkc",
        dest="rkc_enabled",
        action="store_false",
        help="Disable RKC curation",
    )
    parser.set_defaults(rkc_enabled=None)

    parser.add_argument(
        "--rkc-input",
        action="append",
        help="File or directory to curate (repeatable)",
    )
    parser.add_argument(
        "--rkc-unit",
        action="append",
        help="Inline text unit to curate (repeatable)",
    )
    parser.add_argument(
        "--rkc-extensions",
        help=(
            "Comma-separated list of allowed file extensions "
            "(e.g. .md,.txt). Use 'all' to disable extension filtering."
        ),
    )
    parser.add_argument(
        "--rkc-max-bytes",
        type=int,
        default=DEFAULT_RKC_MAX_BYTES,
        help="Max file size in bytes for RKC input (0 = no limit).",
    )
    parser.add_argument(
        "--rkc-artifacts-dir",
        help="Directory for RKC artifacts (default: config.rkc.artifact_dir)",
    )
    parser.add_argument(
        "--rkc-artifact",
        help="Print a single RKC artifact JSON by path",
    )
    parser.add_argument(
        "--rkc-no-artifacts",
        action="store_true",
        help="Disable artifact persistence for RKC runs",
    )

    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug output",
    )
    parser.add_argument(
        "--profile",
        help="Apply a predefined config profile (e.g. jetson-orin-nano)",
    )
    parser.add_argument(
        "--config",
        help="Path to a JSON/YAML config file",
    )
    parser.add_argument(
        "--config-env-prefix",
        default="CHAPPIE__",
        help="Env prefix for config overrides (default: CHAPPIE__)",
    )
    parser.add_argument(
        "--access-pass",
        help="Passphrase for access guard (or set CHAPPIE_ACCESS_PASS)",
    )
    parser.add_argument(
        "--set-access-pass",
        action="store_true",
        help="Set or reset the access guard passphrase",
    )
    parser.add_argument(
        "--access-guard-mode",
        choices=["persistent", "session"],
        help="Access guard mode (persistent/session)",
    )
    parser.add_argument(
        "--access-guard-session",
        action="store_true",
        help="Use session-only access guard (no disk persistence)",
    )

    ca_group = parser.add_argument_group("Access Guard CA")
    ca_group.add_argument(
        "--ca-action",
        choices=["issue", "verify", "revoke", "trust"],
        help="AG-CA action (issue/verify/revoke/trust)",
    )
    ca_group.add_argument(
        "--ca-subject-id",
        help="Subject id for certificate issuance",
    )
    ca_group.add_argument(
        "--ca-role",
        help="Role for certificate issuance (device/service/session/task)",
    )
    ca_group.add_argument(
        "--ca-scope",
        action="append",
        help="Scope for certificate issuance (repeatable)",
    )
    ca_group.add_argument(
        "--ca-ttl-seconds",
        type=int,
        help="TTL in seconds for issued certs",
    )
    ca_group.add_argument(
        "--ca-purpose",
        help="Purpose string for certificate issuance",
    )
    ca_group.add_argument(
        "--ca-run-id",
        help="Run id to bind into the cert (optional)",
    )
    ca_group.add_argument(
        "--ca-step",
        help="Pipeline step to bind into the cert (optional)",
    )
    ca_group.add_argument(
        "--ca-allow-host",
        action="append",
        help="Allowed host (repeatable)",
    )
    ca_group.add_argument(
        "--ca-allow-port",
        action="append",
        help="Allowed port (repeatable)",
    )
    ca_group.add_argument(
        "--ca-cert-id",
        help="Certificate id for verify/revoke",
    )
    ca_group.add_argument(
        "--ca-reason",
        help="Revocation reason",
    )
    ca_group.add_argument(
        "--ca-trust-score",
        type=float,
        help="Set trust score for subject (0.0 - 1.0)",
    )
    ca_group.add_argument(
        "--ca-trust-delta",
        type=float,
        help="Adjust trust score for subject by delta",
    )
    parser.add_argument(
        "--log-level",
        help="Logging level (e.g. INFO, DEBUG)",
    )
    parser.add_argument(
        "--log-json",
        action="store_true",
        help="Enable JSON logging output",
    )
    parser.add_argument(
        "--log-file",
        help="Write logs to a file",
    )

    parser.add_argument(
        "--registry-path",
        default="storage/models/registry.json",
        help="Model registry path (default: storage/models/registry.json)",
    )
    parser.add_argument(
        "--registry-limit",
        type=int,
        help="Limit registry output to last N entries",
    )
    parser.add_argument(
        "--registry-run-id",
        help="Filter registry entries by run id",
    )
    parser.add_argument(
        "--registry-model-id",
        help="Filter registry entries by model id",
    )
    parser.add_argument(
        "--registry-nonzero",
        action="store_true",
        help="Show only registry entries with non-zero eval summaries",
    )
    parser.add_argument(
        "--overview-limit",
        type=int,
        default=5,
        help="Limit recent pipeline runs in overview output (default: 5)",
    )
    parser.add_argument(
        "--overview-save",
        action="store_true",
        help="Save overview as an artifact JSON file",
    )

    parser.add_argument(
        "--llm-model-id",
        help="Hugging Face repo id (e.g. org/model)",
    )
    parser.add_argument(
        "--llm-model-file",
        help="Model filename inside the repo (e.g. model.gguf)",
    )
    parser.add_argument(
        "--llm-url",
        help="Direct model URL (overrides --llm-model-id/--llm-model-file)",
    )
    parser.add_argument(
        "--llm-dest",
        help="Download destination directory (default: storage/models)",
    )

    llm_interface = parser.add_argument_group("LLM interface")
    llm_interface.add_argument(
        "--llm-prompt",
        help="Prompt for llm-interface mode (default: stdin or interactive)",
    )
    llm_interface.add_argument(
        "--llm-kb-profile",
        help="Override KB profile for llm-interface (docs/code/custom)",
    )
    llm_interface.add_argument(
        "--llm-kb-path",
        help="Override KB path for llm-interface (explicit file path)",
    )

    llm_front = parser.add_argument_group("LLM front")
    llm_front.add_argument(
        "--llm-front-force",
        action="store_true",
        help="Run llm-front even if disabled by settings",
    )

    pipeline = parser.add_argument_group("LLM pipeline")
    pipeline.add_argument(
        "--pipeline-task",
        help="Task description for the curation run",
    )
    pipeline.add_argument(
        "--pipeline-preset",
        action="append",
        help="Apply a named pipeline preset (repeatable, supports comma-separated lists).",
    )
    pipeline.add_argument(
        "--pipeline-search-term",
        action="append",
        help="Search term for discovery (repeatable)",
    )
    pipeline.add_argument(
        "--pipeline-source",
        action="append",
        help="Local path or URL to include (repeatable)",
    )
    pipeline.add_argument(
        "--pipeline-inbox",
        help="Inbox directory to scan for curated inputs",
    )
    pipeline.add_argument(
        "--pipeline-inbox-only",
        action="store_true",
        help="Scan only the inbox directory (ignore other sources)",
    )
    auto_batch_group = pipeline.add_mutually_exclusive_group()
    auto_batch_group.add_argument(
        "--pipeline-auto-batch",
        dest="pipeline_auto_batch",
        action="store_true",
        help="Auto-batch large local sources with batch_curation",
    )
    auto_batch_group.add_argument(
        "--pipeline-no-auto-batch",
        dest="pipeline_auto_batch",
        action="store_false",
        help="Disable auto-batch for large local sources",
    )
    pipeline.set_defaults(pipeline_auto_batch=None)
    pipeline.add_argument(
        "--pipeline-auto-batch-threshold-gb",
        type=float,
        help="Auto-batch threshold in GB (default from settings)",
    )
    pipeline.add_argument(
        "--pipeline-auto-batch-target-gb",
        type=float,
        help="Target batch size in GB (0 = auto-tune)",
    )
    pipeline.add_argument(
        "--pipeline-auto-batch-inbox-root",
        help="Inbox root for auto batches (default from settings)",
    )
    pipeline.add_argument(
        "--pipeline-auto-batch-mode",
        choices=["copy", "move", "symlink"],
        help="Staging mode for auto batches (default from settings)",
    )
    pipeline.add_argument(
        "--pipeline-auto-batch-max-batches",
        type=int,
        help="Maximum auto-batch count (0 = no limit)",
    )
    pipeline.add_argument(
        "--pipeline-run-id",
        help="Override the pipeline run id",
    )
    pipeline.add_argument(
        "--pipeline-resume",
        action="store_true",
        help="Resume a pipeline run from an existing manifest",
    )
    pipeline.add_argument(
        "--pipeline-no-auto-resume",
        action="store_true",
        help="Disable auto-resume when --pipeline-run-id points to an existing manifest",
    )
    pipeline.add_argument(
        "--pipeline-no-manifest",
        action="store_true",
        help="Disable dataset manifest generation",
    )
    pipeline.add_argument(
        "--pipeline-no-locks",
        action="store_true",
        help="Disable pipeline resource locks (GPU/inbox/run-id)",
    )
    pipeline.add_argument(
        "--pipeline-lock-wait",
        type=int,
        default=300,
        help="Seconds to wait for locks (0 = no wait, -1 = wait forever)",
    )
    pipeline.add_argument(
        "--pipeline-lock-stale",
        type=int,
        default=3600,
        help="Seconds after which a lock is considered stale",
    )
    pipeline.add_argument(
        "--pipeline-manifest-hash-limit",
        type=int,
        help="Max bytes per file to hash in manifest (default: 5MB)",
    )
    pipeline.add_argument(
        "--pipeline-license-note",
        action="append",
        help="License/provenance note to store in dataset manifest",
    )
    pipeline.add_argument(
        "--pipeline-curator-root",
        help="Path to data_curator scripts (default: custom-llm-lab/data_curator)",
    )
    pipeline.add_argument(
        "--pipeline-workspace-root",
        help="Root directory for pipeline outputs (default: storage/pipelines)",
    )
    pipeline.add_argument(
        "--pipeline-step",
        action="append",
        help=(
            "Run only specific steps (repeatable); on a fresh run include "
            "their prerequisites or use --pipeline-resume"
        ),
    )
    pipeline.add_argument(
        "--pipeline-full",
        action="store_true",
        help="Enable full pipeline (external data_curator scripts)",
    )
    pipeline.add_argument(
        "--pipeline-lite",
        action="store_true",
        help="Run internal-only steps (skip external data_curator scripts)",
    )
    pipeline.add_argument(
        "--pipeline-start-at",
        help="Start pipeline at a step name",
    )
    pipeline.add_argument(
        "--pipeline-stop-after",
        help="Stop pipeline after a step name",
    )
    pipeline.add_argument(
        "--pipeline-search-provider",
        choices=[
            "none",
            "searxng",
            "duckduckgo",
            "openweb",
            "qbittorrent",
            "qbittorrent-cli",
            "qbittorrent_cli",
            "qb-cli",
            "qbt",
            "archie",
            "ftp-auto",
            "ftp_auto",
            "ftp-discover",
            "ftp_discover",
            "ftp",
            "veronica",
            "gopher",
        ],
        default="none",
        help="Search provider for discovery (duckduckgo = public web search)",
    )
    pipeline.add_argument(
        "--pipeline-search-score-mode",
        choices=[
            "off",
            "rank",
            "filter",
            "topk",
            "rank+filter",
            "rank+topk",
            "rank+filter+topk",
            "auto",
        ],
        default="rank",
        help="Search scoring policy (rank/filter/topk/auto)",
    )
    pipeline.add_argument(
        "--pipeline-search-score-min",
        type=float,
        help="Min score for filter modes (default: 0.0)",
    )
    pipeline.add_argument(
        "--pipeline-search-score-top-k",
        type=int,
        help="Keep top K scored results for topk modes (default: 0 = no limit)",
    )
    pipeline.add_argument(
        "--searx-url",
        help="SearxNG base URL (e.g. http://localhost:8080)",
    )
    pipeline.add_argument(
        "--qb-url",
        help="qBittorrent Web API URL (e.g. http://localhost:8080)",
    )
    pipeline.add_argument(
        "--qb-username",
        help="qBittorrent username",
    )
    pipeline.add_argument(
        "--qb-password",
        help="qBittorrent password",
    )
    pipeline.add_argument(
        "--qb-cli-command",
        help="qBittorrent CLI command template (use {term} placeholder)",
    )
    pipeline.add_argument(
        "--qb-cli-timeout",
        type=int,
        help="qBittorrent CLI timeout in seconds",
    )
    pipeline.add_argument(
        "--archie-url",
        help="Archie search URL (use {query} placeholder or q=)",
    )
    pipeline.add_argument(
        "--archie-timeout",
        type=int,
        help="Archie search timeout in seconds",
    )
    pipeline.add_argument(
        "--archie-max-results",
        type=int,
        help="Archie max results (default: 200)",
    )
    pipeline.add_argument(
        "--qb-plugins",
        default="all",
        help="qBittorrent plugins (default: all)",
    )
    pipeline.add_argument(
        "--qb-category",
        default="all",
        help="qBittorrent category (default: all)",
    )
    pipeline.add_argument(
        "--qb-download-dir",
        help="qBittorrent download directory",
    )
    pipeline.add_argument(
        "--ftp-host",
        help="FTP host for ftp search (e.g. ftp.example.com)",
    )
    pipeline.add_argument(
        "--ftp-seed-host",
        action="append",
        help="FTP seed host (repeatable, used when --ftp-host is empty)",
    )
    pipeline.add_argument(
        "--ftp-port",
        type=int,
        help="FTP port (default: 21)",
    )
    pipeline.add_argument(
        "--ftp-user",
        help="FTP username (default: anonymous)",
    )
    pipeline.add_argument(
        "--ftp-password",
        help="FTP password",
    )
    pipeline.add_argument(
        "--ftp-base-dir",
        help="FTP base directory (default: /)",
    )
    pipeline.add_argument(
        "--ftp-max-depth",
        type=int,
        help="FTP traversal depth (default: 3)",
    )
    pipeline.add_argument(
        "--ftp-max-results",
        type=int,
        help="FTP result limit (default: 200)",
    )
    pipeline.add_argument(
        "--ftp-timeout",
        type=int,
        help="FTP timeout in seconds (default: 20)",
    )
    pipeline.add_argument(
        "--gopher-host",
        help="Gopher host for gopher search (e.g. gopher.floodgap.com)",
    )
    pipeline.add_argument(
        "--veronica-host",
        help="Veronica gopher host (e.g. gopher.floodgap.com)",
    )
    pipeline.add_argument(
        "--veronica-port",
        type=int,
        help="Veronica gopher port (default: 70)",
    )
    pipeline.add_argument(
        "--veronica-selector",
        help="Veronica selector (type-7 search selector)",
    )
    pipeline.add_argument(
        "--veronica-max-results",
        type=int,
        help="Veronica result limit (default: 200)",
    )
    pipeline.add_argument(
        "--veronica-timeout",
        type=int,
        help="Veronica timeout in seconds (default: 20)",
    )
    pipeline.add_argument(
        "--veronica-seed-host",
        action="append",
        help="Veronica seed host (repeatable, used when --veronica-host is empty)",
    )
    pipeline.add_argument(
        "--gopher-seed-host",
        action="append",
        help="Gopher seed host (repeatable, used when --gopher-host is empty)",
    )
    pipeline.add_argument(
        "--gopher-port",
        type=int,
        help="Gopher port (default: 70)",
    )
    pipeline.add_argument(
        "--gopher-selector",
        help="Gopher selector (type-7 search selector or directory path)",
    )
    pipeline.add_argument(
        "--gopher-max-results",
        type=int,
        help="Gopher result limit (default: 200)",
    )
    pipeline.add_argument(
        "--gopher-timeout",
        type=int,
        help="Gopher timeout in seconds (default: 20)",
    )
    pipeline.add_argument(
        "--pipeline-allow-torrents",
        action="store_true",
        help="Allow torrent search/queueing",
    )
    pipeline.add_argument(
        "--pipeline-download",
        action="store_true",
        help="Enable downloads for HTTP/torrent sources",
    )
    pipeline.add_argument(
        "--pipeline-download-search-results",
        action="store_true",
        help="Also download URLs discovered by search",
    )
    pipeline.add_argument(
        "--pipeline-download-backend",
        choices=["auto", "aria2c", "transmission", "qbittorrent"],
        default="auto",
        help="Download backend for magnet/torrent sources (default: auto)",
    )
    pipeline.add_argument(
        "--pipeline-download-no-wait",
        action="store_true",
        help="Do not wait for torrent downloads to finish (backend-dependent)",
    )
    pipeline.add_argument(
        "--pipeline-seed",
        action="store_true",
        help="Allow seeding after download (backend-dependent)",
    )
    pipeline.add_argument(
        "--pipeline-seed-ratio",
        type=float,
        help="Seed ratio limit (default: 0.02)",
    )
    pipeline.add_argument(
        "--pipeline-seed-time-min",
        type=int,
        help="Seed time limit in minutes (default: 15)",
    )
    pipeline.add_argument(
        "--pipeline-upload-kbps",
        type=int,
        help="Upload limit in KB/s while seeding (default: 200)",
    )
    pipeline.add_argument(
        "--pipeline-transmission-host",
        help="Transmission RPC host (default: 127.0.0.1)",
    )
    pipeline.add_argument(
        "--pipeline-transmission-port",
        type=int,
        help="Transmission RPC port (default: 9091)",
    )
    pipeline.add_argument(
        "--pipeline-transmission-user",
        help="Transmission RPC username (optional)",
    )
    pipeline.add_argument(
        "--pipeline-transmission-pass",
        help="Transmission RPC password (optional)",
    )
    pipeline.add_argument(
        "--pipeline-download-max-bytes",
        type=int,
        help="Max bytes per download (default: 50MB, 0 = unlimited)",
    )
    pipeline.add_argument(
        "--pipeline-download-cache-mode",
        choices=["off", "bridge", "cache"],
        default="off",
        help="Cache bridge mode for HTTP downloads (off/bridge)",
    )
    pipeline.add_argument(
        "--pipeline-download-cache-dir",
        help="Cache directory for HTTP downloads",
    )
    pipeline.add_argument(
        "--pipeline-auto-verify",
        action="store_true",
        help="Auto-copy classified.jsonl to classified_verified.jsonl",
    )
    pipeline.add_argument(
        "--pipeline-operator-curated",
        action="store_true",
        help=(
            "Treat the selected source folder as operator-curated for full export; "
            "deterministic quality/provenance gates still apply and no semantic "
            "human-review claim is made"
        ),
    )
    pipeline.add_argument(
        "--pipeline-allow",
        action="append",
        help="Allowlist pattern for scan paths (repeatable)",
    )
    pipeline.add_argument(
        "--pipeline-deny",
        action="append",
        help="Denylist pattern for scan paths (repeatable)",
    )
    pipeline.add_argument(
        "--pipeline-allow-file",
        help="Path to allowlist patterns file",
    )
    pipeline.add_argument(
        "--pipeline-deny-file",
        help="Path to denylist patterns file",
    )
    pipeline.add_argument(
        "--pipeline-scan-language-map",
        help=(
            "JSON mapping for folder name language hints "
            "(e.g. '{\"de\":[\"de\",\"deu\"],\"en\":[\"en\",\"eng\"]}' or file path)."
        ),
    )
    pipeline.add_argument(
        "--pipeline-scan-language",
        action="append",
        help="Scan only items that match these languages (repeatable or comma-separated).",
    )
    pipeline.add_argument(
        "--pipeline-scan-language-include-unknown",
        action="store_true",
        help="Include items without language match when scan language filter is set.",
    )
    pipeline.add_argument(
        "--pipeline-auto-deny",
        dest="pipeline_auto_deny",
        action="store_true",
        default=None,
        help="Validate allowlist entries with ffprobe and emit a per-run denylist",
    )
    pipeline.add_argument(
        "--pipeline-no-auto-deny",
        dest="pipeline_auto_deny",
        action="store_false",
        help="Disable auto denylist validation",
    )
    pipeline.add_argument(
        "--pipeline-auto-deny-path",
        help="Target path for the auto-generated denylist (default: <workspace>/denylist_auto.txt)",
    )
    pipeline.add_argument(
        "--pipeline-ffprobe",
        default="ffprobe",
        help="Path to ffprobe binary for auto denylist generation",
    )
    pipeline.add_argument(
        "--pipeline-quality",
        action="store_true",
        help="Enable quality gate for the training dataset",
    )
    pipeline.add_argument(
        "--pipeline-quality-min-chars",
        type=int,
        default=200,
        help="Quality gate min chars (default: 200)",
    )
    pipeline.add_argument(
        "--pipeline-quality-max-chars",
        type=int,
        default=4000,
        help="Quality gate max chars (default: 4000)",
    )
    pipeline.add_argument(
        "--pipeline-quality-lang",
        help="Comma-separated language filter (requires langdetect)",
    )
    pipeline.add_argument(
        "--pipeline-quality-keywords-from-dataset",
        action="store_true",
        help="Use dataset keywords for quality filtering",
    )
    pipeline.add_argument(
        "--pipeline-quality-keyword-field",
        default="keywords",
        help="Dataset keyword field name (default: keywords)",
    )
    pipeline.add_argument(
        "--pipeline-quality-keyword-min-hits",
        type=int,
        default=1,
        help="Minimum keyword hits when using dataset keywords",
    )
    pipeline.add_argument(
        "--pipeline-evaluate",
        action="store_true",
        help="Generate evaluation report for training dataset",
    )
    pipeline.add_argument(
        "--pipeline-eval-max-records",
        type=int,
        help="Max records to sample for evaluation (default: 20000)",
    )
    pipeline.add_argument(
        "--pipeline-teaching-gold",
        help="Offline teaching-unit gold specification JSON; evaluation fails until it passes.",
    )
    pipeline.add_argument(
        "--pipeline-teaching-gold-manual-review",
        help="JSON decisions for the deterministic human sample in the teaching gold report.",
    )
    pipeline.add_argument(
        "--pipeline-transcribe",
        action="store_true",
        help="Enable media transcription/OCR step",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-engine",
        choices=["auto", "faster-whisper", "whisper", "vosk"],
        default="auto",
        help="Transcription engine (default: auto)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-model",
        default="small",
        help="Transcription model name",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-language",
        help="Transcription language hint (e.g. en, de)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-quality-preset",
        choices=["auto", "balanced", "high-accuracy", "max-accuracy"],
        default=None,
        help="Transcription quality preset (default: balanced).",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-prefer-subtitles",
        dest="pipeline_transcribe_prefer_subtitles",
        action="store_true",
        help="Prefer matching .srt/.vtt subtitles over ASR when available.",
    )
    pipeline.add_argument(
        "--pipeline-no-transcribe-prefer-subtitles",
        dest="pipeline_transcribe_prefer_subtitles",
        action="store_false",
        help="Disable subtitle preference for media transcription.",
    )
    pipeline.set_defaults(pipeline_transcribe_prefer_subtitles=None)
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-min-chars",
        type=int,
        default=None,
        help="Minimum subtitle chars to accept as transcript (default: 200).",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-policy",
        choices=["off", "prefer", "require"],
        help="Subtitle policy (off, prefer, require).",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-quality-check",
        action="store_true",
        help="Enable subtitle quality checks before accepting subtitles.",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-min-words",
        type=int,
        help="Minimum subtitle words to accept (0 = disabled).",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-min-alnum-ratio",
        type=float,
        help="Minimum subtitle alnum ratio (0 = disabled).",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-max-repeat-line-ratio",
        type=float,
        help="Maximum ratio of repeated subtitle lines (0 = disabled).",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-audit",
        action="store_true",
        help="Run ASR alongside subtitles and record audit metrics.",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-audit-threshold",
        type=float,
        help="Similarity threshold to flag subtitle audit mismatches (default: 0.85).",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-audit-output",
        help="Override subtitle audit JSONL output path.",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-audit-fallback",
        action="store_true",
        help="Fallback to ASR when subtitle audit mismatch is flagged.",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-subtitle-missing-path",
        help="Path for JSONL listing media without usable subtitles.",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-auto-language",
        action="store_true",
        help="Auto-detect language and route transcription models",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-language-map",
        help="JSON mapping or JSON file path for language routing",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-language-order",
        action="append",
        help="Process transcribe inputs in language order (repeatable or comma-separated).",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-detect-model",
        default="tiny",
        help="Model name for language detection (faster-whisper/whisper)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-detect-seconds",
        type=int,
        default=30,
        help="Seconds to sample for language detection (0 = full file)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-device",
        default="auto",
        help="Transcription device hint (auto, cpu, cuda)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-faster-whisper-batch-size",
        type=int,
        default=0,
        help="faster-whisper batch size (0 = default)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-faster-whisper-beam-size",
        type=int,
        default=0,
        help="faster-whisper beam size (0 = default)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-faster-whisper-compute-type",
        default="",
        help="faster-whisper compute type (e.g. float16, int8_float16)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-faster-whisper-cpu-threads",
        type=int,
        default=0,
        help="faster-whisper CPU threads (0 = default)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-faster-whisper-vad-filter",
        action="store_true",
        help="Enable VAD filtering for faster-whisper",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-auto-tune",
        dest="pipeline_transcribe_auto_tune",
        action="store_true",
        default=None,
        help="Auto-tune faster-whisper batch/beam/cpu settings for throughput",
    )
    pipeline.add_argument(
        "--pipeline-no-transcribe-auto-tune",
        dest="pipeline_transcribe_auto_tune",
        action="store_false",
        help="Disable faster-whisper auto-tuning even when max-performance is active",
    )
    pipeline.add_argument(
        "--pipeline-chunk-engine",
        choices=["python", "rust"],
        default=None,
        help="Chunking engine (default: rust from settings; python is an explicit override)",
    )
    pipeline.add_argument(
        "--pipeline-chunk-engine-bin",
        default="",
        help="External chunk engine binary path",
    )
    pipeline.add_argument(
        "--pipeline-chunk-tokenizer-json",
        default="",
        help="Tokenizer JSON path for rust chunk engine",
    )
    pipeline.add_argument(
        "--pipeline-code-max-lines",
        type=int,
        help="Max lines per code chunk (default from settings)",
    )
    pipeline.add_argument(
        "--pipeline-code-overlap-lines",
        type=int,
        help="Line overlap between code chunks (default from settings)",
    )
    pipeline.add_argument(
        "--pipeline-dedup-engine",
        choices=["python", "rust"],
        default=None,
        help="Dedup engine (default: rust from settings; python is an explicit override)",
    )
    pipeline.add_argument(
        "--pipeline-dedup-engine-bin",
        default="",
        help="External dedup engine binary path",
    )
    pipeline.add_argument(
        "--pipeline-parquet-mirror",
        action="store_true",
        help="Mirror JSONL outputs to Parquet when possible",
    )
    pipeline.add_argument(
        "--pipeline-parquet-dir",
        default="",
        help="Output directory for Parquet mirrors",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-max-chars",
        type=int,
        default=200_000,
        help="Max characters per transcription entry",
    )
    pipeline.add_argument(
        "--pipeline-performance-preset",
        choices=["balanced", "max-performance", "auto"],
        default="auto",
        help="Performance preset for large pipeline runs (default: auto)",
    )
    pipeline.add_argument(
        "--pipeline-performance-large-threshold",
        type=int,
        help="Record threshold for auto max-performance (default from settings)",
    )
    pipeline.add_argument(
        "--pipeline-progressive",
        dest="pipeline_progressive",
        action="store_true",
        default=None,
        help="Allow overlapping long steps when outputs are ready (default from settings)",
    )
    pipeline.add_argument(
        "--pipeline-no-progressive",
        dest="pipeline_progressive",
        action="store_false",
        help="Disable progressive overlap for long steps",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-ocr-pdf",
        action="store_true",
        help="Enable OCR for PDFs (ocrmypdf required)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-ocr-policy",
        choices=["off", "fallback", "heuristic", "force"],
        help="OCR policy (off, fallback, heuristic, force).",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-ocr-engine",
        choices=["tesseract", "easyocr"],
        default="tesseract",
        help="OCR engine for PDFs (default: tesseract)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-ocr-lang",
        default="eng",
        help="OCR language (default: eng)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-ocr-tessdata",
        help="TESSDATA_PREFIX override for OCR (directory with traineddata files)",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-pdf-images",
        action="store_true",
        help="Extract PDF images and add placeholders during transcribe step",
    )
    pipeline.add_argument(
        "--pipeline-transcribe-pdf-images-dir",
        help="Directory for extracted PDF images (default: <workspace>/pdf_images)",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe",
        dest="pipeline_fast_transcribe",
        action="store_true",
        help="Enable the fast transcriber before the main transcribe step (default: on).",
    )
    pipeline.add_argument(
        "--pipeline-no-fast-transcribe",
        dest="pipeline_fast_transcribe",
        action="store_false",
        help="Disable the fast transcriber and fall back to the default transcribe script.",
    )
    pipeline.set_defaults(pipeline_fast_transcribe=None)
    pipeline.add_argument(
        "--pipeline-fast-transcribe-model-id",
        default="base",
        help="faster-whisper model id for the fast transcriber (default: base)",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-compute-type",
        default="float32",
        help="Compute type for the fast transcriber (default: float32)",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-beam-size",
        type=int,
        default=5,
        help="Beam size for the fast transcriber (default: 5)",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-temperature",
        type=float,
        default=0.2,
        help="Temperature for the fast transcriber (default: 0.2)",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-chunk-length",
        type=float,
        default=30.0,
        help="Chunk length in seconds for the fast transcriber (default: 30.0)",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-batch-size",
        type=int,
        default=3,
        help="Batch size for the fast transcriber (default: 3)",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-deny-keywords",
        default="",
        help="Comma-separated keywords to skip for fast transcribe (default: none)",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-preextract",
        dest="pipeline_fast_transcribe_preextract",
        action="store_true",
        help="Pre-extract audio with ffmpeg before fast transcribe (experimental).",
    )
    pipeline.add_argument(
        "--pipeline-no-fast-transcribe-preextract",
        dest="pipeline_fast_transcribe_preextract",
        action="store_false",
        help="Disable audio pre-extract for fast transcribe.",
    )
    pipeline.set_defaults(pipeline_fast_transcribe_preextract=None)
    pipeline.add_argument(
        "--pipeline-fast-transcribe-preextract-workers",
        type=int,
        default=2,
        help="Concurrent ffmpeg pre-extract workers (default: 2).",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-preextract-hwaccel",
        choices=["auto", "none", "cuda"],
        default="auto",
        help="ffmpeg hwaccel for pre-extract (default: auto).",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-preextract-keep",
        action="store_true",
        help="Keep pre-extracted audio files (default: cleanup).",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-preextract-allow-fallback",
        action="store_true",
        help="Allow fallback to source file if pre-extract/hwaccel fails.",
    )
    pipeline.add_argument(
        "--pipeline-fast-transcribe-preextract-dir",
        help="Directory for pre-extracted audio cache.",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm",
        action="store_true",
        help="Refine teaching units with an LLM",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-provider",
        choices=["llama_cpp", "transformers"],
        help="LLM provider for teaching refinement (default: config.llm.provider)",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-model-path",
        help="GGUF model path for llama.cpp",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-model-id",
        help="Model id for transformers",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-thinking-mode",
        choices=["fast", "adaptive", "deep"],
        default="fast",
        help="Thinking mode for teaching refinement",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-languages",
        default="de,en",
        help="Comma-separated languages for teaching refinement",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-max-tokens",
        type=int,
        help="Max new tokens for teaching refinement",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-max-output-chars",
        type=int,
        help="Max output characters for teaching refinement",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-require-quote",
        dest="pipeline_teach_llm_require_quote",
        action="store_true",
        help="Require at least one direct quote from source excerpts in teaching refinement.",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-allow-no-quote",
        dest="pipeline_teach_llm_require_quote",
        action="store_false",
        help="Allow teaching refinement outputs without excerpt quotes.",
    )
    pipeline.set_defaults(pipeline_teach_llm_require_quote=None)
    pipeline.add_argument(
        "--pipeline-teach-llm-quote-min-words",
        type=int,
        default=4,
        help="Minimum words for a valid excerpt quote (default: 4).",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-max-retries",
        type=int,
        default=2,
        help="Max retries when quote validation fails (default: 2).",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-temperature",
        type=float,
        help="Temperature for teaching refinement",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-quantization",
        choices=["none", "4bit", "8bit"],
        default=None,
        help="Quantization mode for teaching refinement (default: LLM config)",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-max-gpu-memory",
        type=float,
        help="Max GPU memory in GB for teach-LLM (transformers device_map auto)",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-boost-mode",
        choices=["off", "safe", "full", "auto"],
        default="auto",
        help="Boost mode for teach-LLM refinement prompts",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-boost-use-llm",
        action="store_true",
        help="Use the LLM to plan + generate boosted instructions",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-boost-language",
        help="Override boost language (de/en)",
    )
    pipeline.add_argument(
        "--pipeline-print-summary",
        action="store_true",
        help="Print pipeline_summary.json after completion",
    )

    assistant_group = parser.add_argument_group("Assistant Builder")
    assistant_group.add_argument(
        "--assistant-spec",
        help="Path to assistant builder JSON spec",
    )
    assistant_group.add_argument(
        "--assistant-dry-run",
        action="store_true",
        help="Print resolved assistant spec and exit",
    )
    assistant_group.add_argument(
        "--assistant-print-summary",
        action="store_true",
        help="Print assistant builder pipeline summary JSON",
    )

    boost_group = parser.add_argument_group("Boost")
    boost_group.add_argument(
        "--boost-prompt",
        help="Prompt to boost (prefix with @ to read from file)",
    )
    boost_group.add_argument(
        "--boost-output",
        help="Write boost JSON result to file",
    )
    boost_group.add_argument(
        "--boost-language",
        help="Override boost language (de/en)",
    )
    boost_group.add_argument(
        "--boost-answer",
        action="store_true",
        help="Generate an LLM answer using the boosted prompt",
    )
    boost_group.add_argument(
        "--boost-use-tools",
        action="store_true",
        help="Allow tool calls when generating the boosted answer",
    )
    boost_group.add_argument(
        "--boost-answer-output",
        help="Write boosted answer to file",
    )
    boost_group.add_argument(
        "--boost-max-gpu-memory",
        type=float,
        help="Override max GPU memory (GB) for boost LLM (transformers)",
    )
    boost_group.add_argument(
        "--boost-answer-thinking-mode",
        choices=["fast", "adaptive", "deep"],
        default="fast",
        help="Thinking mode for boosted answer (default: fast)",
    )
    boost_group.add_argument(
        "--boost-answer-max-tokens",
        type=int,
        help="Max new tokens for boosted answer",
    )
    boost_group.add_argument(
        "--boost-answer-max-chars",
        type=int,
        help="Max characters for boosted prompt before answering",
    )
    pipeline.add_argument(
        "--pipeline-teach-llm-max-units",
        type=int,
        help="Limit number of units to refine",
    )
    teach_quality_group = pipeline.add_mutually_exclusive_group()
    teach_quality_group.add_argument(
        "--pipeline-teach-quality",
        dest="pipeline_teach_quality",
        action="store_true",
        help="Enable teaching unit quality gate",
    )
    teach_quality_group.add_argument(
        "--pipeline-no-teach-quality",
        dest="pipeline_teach_quality",
        action="store_false",
        help="Disable teaching unit quality gate",
    )
    pipeline.set_defaults(pipeline_teach_quality=None)
    pipeline.add_argument(
        "--pipeline-teach-quality-min-instruction-chars",
        type=int,
        default=10,
        help="Min instruction chars for teaching units (default: 10)",
    )
    pipeline.add_argument(
        "--pipeline-teach-quality-min-input-chars",
        type=int,
        default=120,
        help="Min input chars for teaching units (default: 120)",
    )
    pipeline.add_argument(
        "--pipeline-teach-quality-min-output-chars",
        type=int,
        default=60,
        help="Min output chars for teaching units (default: 60)",
    )
    pipeline.add_argument(
        "--pipeline-teach-quality-max-output-chars",
        type=int,
        default=4000,
        help="Max output chars for teaching units (default: 4000)",
    )
    pipeline.add_argument(
        "--pipeline-teach-quality-min-bullets",
        type=int,
        default=2,
        help="Min bullet points per teaching unit (default: 2)",
    )
    pipeline.add_argument(
        "--pipeline-teach-quality-max-bullets",
        type=int,
        default=12,
        help="Max bullet points per teaching unit (default: 12)",
    )
    pipeline.add_argument(
        "--pipeline-teach-quality-min-overlap",
        type=float,
        default=0.35,
        help="Min overlap ratio between output and input (default: 0.35)",
    )
    pipeline.add_argument(
        "--pipeline-teach-quality-max-output-ratio",
        type=float,
        default=1.15,
        help="Max output/input char ratio (default: 1.15; allows bullet formatting)",
    )
    pipeline.add_argument(
        "--pipeline-teach-quality-allow-fallback",
        action="store_true",
        help=(
            "Explicitly allow exporting the unfiltered teaching dataset when "
            "the quality gate rejects every unit (unsafe; recorded in the report)"
        ),
    )
    pipeline.add_argument(
        "--pipeline-teach-quality-preset",
        choices=["small", "default", "strict"],
        help="Preset thresholds for teaching unit quality gate",
    )
    curriculum_group = pipeline.add_mutually_exclusive_group()
    curriculum_group.add_argument(
        "--pipeline-curriculum",
        dest="pipeline_curriculum",
        action="store_true",
        help="Enable curriculum ordering for teaching units",
    )
    curriculum_group.add_argument(
        "--pipeline-no-curriculum",
        dest="pipeline_curriculum",
        action="store_false",
        help="Disable curriculum ordering for teaching units",
    )
    pipeline.set_defaults(pipeline_curriculum=None)
    pipeline.add_argument(
        "--pipeline-rkc",
        action="store_true",
        help="Enable RKC gating for teaching units",
    )
    pipeline.add_argument(
        "--pipeline-no-rkc",
        action="store_true",
        help="Disable RKC gating even if config enables it",
    )
    pipeline.add_argument(
        "--pipeline-train-script",
        help="Training script path (default: scripts/train_unsloth.py)",
    )
    pipeline.add_argument(
        "--pipeline-train-engine",
        choices=["auto", "stub", "unsloth", "transformers", "nemo"],
        help="Training engine selector (auto chooses unsloth if available, else stub).",
    )
    pipeline.add_argument(
        "--pipeline-train-stub",
        action="store_true",
        help="Use built-in stub trainer (no training dependencies)",
    )
    pipeline.add_argument(
        "--pipeline-train-real",
        action="store_true",
        help="Run training script even in lite mode (default: off)",
    )
    pipeline.add_argument(
        "--pipeline-train-model-id",
        help="Model id for training",
    )
    pipeline.add_argument(
        "--pipeline-train-dataset",
        help="Dataset file for training",
    )
    pipeline.add_argument(
        "--pipeline-train-output-dir",
        help="Output directory for trained model",
    )
    pipeline.add_argument(
        "--pipeline-train-allow-download",
        action="store_true",
        help="Allow training model downloads (default: local files only)",
    )
    pipeline.add_argument(
        "--pipeline-train-arg",
        action="append",
        help="Extra training script arg (repeatable, e.g. --pipeline-train-arg --max-seq-length=1024)",
    )

    memory_group = parser.add_argument_group("Memory Query")
    memory_group.add_argument(
        "--memory-level",
        choices=["stm", "mtm", "ltm", "all"],
        default="all",
        help="Memory level to query (default: all)",
    )
    memory_group.add_argument(
        "--memory-id",
        help="Filter by memory id (prefix or substring)",
    )
    memory_group.add_argument(
        "--memory-tag",
        action="append",
        help="Filter by tag (repeatable, requires all tags)",
    )
    memory_group.add_argument(
        "--memory-source",
        help="Filter by source field",
    )
    memory_group.add_argument(
        "--memory-text",
        help="Substring match in content",
    )
    memory_group.add_argument(
        "--memory-after",
        help="Filter by created_at >= ISO timestamp",
    )
    memory_group.add_argument(
        "--memory-before",
        help="Filter by created_at <= ISO timestamp",
    )
    memory_group.add_argument(
        "--memory-sort",
        choices=["created_at", "importance", "id"],
        default="created_at",
        help="Sort results by field (default: created_at)",
    )
    memory_group.add_argument(
        "--memory-order",
        choices=["desc", "asc"],
        default="desc",
        help="Sort order (default: desc)",
    )
    memory_group.add_argument(
        "--memory-limit",
        type=int,
        default=50,
        help="Limit results (0 = all)",
    )
    memory_group.add_argument(
        "--memory-show-content",
        action="store_true",
        help="Include full content and metadata in output",
    )

    workflow_group = parser.add_argument_group("Workflow Runner")
    workflow_group.add_argument(
        "--workflow-path",
        action="append",
        help="Path to a workflow YAML file (repeatable)",
    )
    workflow_group.add_argument(
        "--workflow-dir",
        default="workflows/examples",
        help="Directory with workflow YAML files (default: workflows/examples)",
    )
    workflow_group.add_argument(
        "--workflow-id",
        action="append",
        help="Run only workflows with this id (repeatable)",
    )
    workflow_group.add_argument(
        "--workflow-output-root",
        help="Override workflow storage.save_to root (relative or absolute)",
    )
    workflow_group.add_argument(
        "--workflow-validate-only",
        action="store_true",
        help="Validate workflow YAML without executing steps or writing outputs",
    )
    workflow_group.add_argument(
        "--workflow-skip-llm",
        action="store_true",
        help="Skip workflows containing experimental llm.generate steps",
    )

    artifacts_group = parser.add_argument_group("Artifacts")
    artifacts_group.add_argument(
        "--artifact-dir",
        default="storage/artifacts",
        help="Artifact directory (default: storage/artifacts)",
    )
    artifacts_group.add_argument(
        "--artifact-type",
        help="Filter artifacts by type",
    )
    artifacts_group.add_argument(
        "--artifact-source",
        help="Filter artifacts by source",
    )
    artifacts_group.add_argument(
        "--artifact-path",
        help="Print a single artifact JSON by path",
    )

    log_group = parser.add_argument_group("Log Report")
    log_group.add_argument(
        "--log-run-id",
        help="Pipeline run id for log report (default: latest)",
    )
    log_group.add_argument(
        "--log-events-path",
        help="Override pipeline_events.jsonl path",
    )
    log_group.add_argument(
        "--log-fatal-path",
        help="Override fatal_errors.jsonl path",
    )
    log_group.add_argument(
        "--log-limit",
        type=int,
        default=200,
        help="Limit number of log events (0 = all)",
    )

    parsed = parser.parse_args(normalized_argv)
    if parsed.pipeline_full and parsed.pipeline_lite:
        parser.error("--pipeline-full and --pipeline-lite are mutually exclusive")

    explicit_options = {
        token.split("=", 1)[0]
        for token in normalized_argv
        if token.startswith("--")
    }
    has_pipeline_options = any(token.startswith("--pipeline-") for token in explicit_options)
    has_workflow_options = any(token.startswith("--workflow-") for token in explicit_options)
    if has_pipeline_options and parsed.mode != "llm-pipeline":
        parser.error("pipeline options require --mode llm-pipeline")
    if has_workflow_options and parsed.mode != "workflow":
        parser.error("workflow options require --mode workflow")

    # Defaults are applied later from settings.  Remember whether a training
    # engine was an actual user choice so that Lite can safely force the stub
    # without erasing an explicit ``--pipeline-train-engine`` override.
    parsed._pipeline_train_engine_explicit = any(
        token == "--pipeline-train-engine"
        or token.startswith("--pipeline-train-engine=")
        for token in normalized_argv
    )
    return parsed


def _parse_extensions(raw: Optional[str]) -> Optional[Set[str]]:
    if raw is None:
        return set(DEFAULT_RKC_EXTENSIONS)
    normalized = raw.strip().lower()
    if normalized in {"all", "*"}:
        return None
    extensions = set()
    for item in raw.split(","):
        item = item.strip().lower()
        if not item:
            continue
        if not item.startswith("."):
            item = f".{item}"
        extensions.add(item)
    return extensions


def _split_csv(values: Optional[List[str]]) -> List[str]:
    if not values:
        return []
    items: List[str] = []
    for raw in values:
        for part in str(raw).split(","):
            value = part.strip().lower()
            if value and value not in items:
                items.append(value)
    return items


def _collect_files(
    inputs: List[str],
    *,
    allowed_exts: Optional[Set[str]],
    max_bytes: int,
) -> Tuple[List[Path], List[str], List[str]]:
    files: List[Path] = []
    errors: List[str] = []
    skipped: List[str] = []

    for raw in inputs:
        path = Path(raw)
        if path.is_dir():
            for entry in sorted(path.rglob("*")):
                if entry.is_file():
                    files.append(entry)
        elif path.is_file():
            files.append(path)
        else:
            errors.append(f"Missing path: {raw}")

    filtered: List[Path] = []
    for path in files:
        if allowed_exts is not None and path.suffix:
            if path.suffix.lower() not in allowed_exts:
                skipped.append(f"Skipped by extension: {path}")
                continue

        if max_bytes > 0:
            try:
                size = path.stat().st_size
            except OSError as exc:
                errors.append(f"{path}: {exc}")
                continue
            if size > max_bytes:
                skipped.append(f"Skipped by size ({size} bytes): {path}")
                continue

        filtered.append(path)

    return filtered, errors, skipped


def _summarize_results(results: List[dict]) -> dict:
    counts = {
        "total": len(results),
        "include": 0,
        "exclude": 0,
        "review": 0,
        "unreviewed": 0,
    }
    for item in results:
        decision = item.get("decision", "unreviewed")
        if decision in counts:
            counts[decision] += 1
        else:
            counts["unreviewed"] += 1
    return counts


def _list_rkc_artifacts(args: argparse.Namespace, config: ChappieConfig) -> None:
    if args.rkc_artifact:
        _print_rkc_artifact(Path(args.rkc_artifact))
        return

    root = Path(args.rkc_artifacts_dir) if args.rkc_artifacts_dir else Path(config.rkc.artifact_dir)
    if not root.exists():
        print(f"[RKC] Artifact dir not found: {root}")
        return

    artifacts = sorted(root.glob("rkc_curation_report_*.json"))
    if not artifacts:
        print(f"[RKC] No RKC artifacts found in {root}")
        return

    for path in artifacts:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[RKC] Failed to read {path}: {exc}", file=sys.stderr)
            continue

        content = payload.get("content", {})
        summary = content.get("summary") or _summarize_results(content.get("results", []))
        created_at = payload.get("created_at", "unknown")
        print(
            "[RKC] Artifact:",
            path,
            f"(created_at={created_at})",
            f"summary={summary}",
        )


def _print_rkc_artifact(path: Path) -> None:
    if not path.exists():
        print(f"[RKC] Artifact not found: {path}")
        return

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[RKC] Failed to read {path}: {exc}", file=sys.stderr)
        return

    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _run_llm_download(args: argparse.Namespace, config: ChappieConfig) -> None:
    spec = ModelDownloadSpec(
        model_id=args.llm_model_id or config.llm.model_id,
        model_file=args.llm_model_file or config.llm.model_file,
        url=args.llm_url,
        destination=Path(args.llm_dest) if args.llm_dest else None,
    )
    settings = load_settings(SETTINGS_PATH)
    log_router = LogRouter.from_settings(settings)
    network_policy = _build_network_policy(settings, log_router)
    path = download_model(spec, policy=network_policy)
    print(f"[LLM] Downloaded to: {path}")
    print(f"[LLM] Set config.llm.model_path to: {path}")


def _run_llm_interface(args: argparse.Namespace, config: ChappieConfig, settings: Dict[str, Any]) -> None:
    prompt = args.llm_prompt
    if not prompt:
        if sys.stdin.isatty():
            prompt = input("LLM prompt: ").strip()
        else:
            prompt = sys.stdin.read().strip()
    if not prompt:
        raise RuntimeError("LLM interface requires a prompt (use --llm-prompt or stdin).")
    log_router = LogRouter.from_settings(settings)
    pipeline = LLMInterfacePipeline(config=config, settings=settings, log_router=log_router)
    context: Dict[str, Any] = {"source": "cli"}
    if args.llm_kb_profile:
        context["kb_profile"] = args.llm_kb_profile
    if args.llm_kb_path:
        context["kb_path"] = args.llm_kb_path
    result = pipeline.run(prompt, context=context)
    print(result.get("response", ""))


def _run_access_guard_ca(args: argparse.Namespace, settings: Dict[str, Any]) -> None:
    action = args.ca_action
    if not action:
        raise RuntimeError("--ca-action is required in access-guard-ca mode.")
    ca = AccessGuardCA(settings=settings)
    if action == "issue":
        subject_id = args.ca_subject_id or str(settings.get("device_id") or "").strip()
        if not subject_id:
            raise RuntimeError("--ca-subject-id is required if device_id is unset.")
        role = args.ca_role or "session"
        scopes = args.ca_scope or (settings.get("access_guard_ca") or {}).get("default_scopes") or ["network.*"]
        ttl = args.ca_ttl_seconds
        if ttl is None:
            role_ttls = (settings.get("access_guard_ca") or {}).get("role_ttl_seconds") or {}
            ttl = int(role_ttls.get(role, (settings.get("access_guard_ca") or {}).get("max_ttl_seconds", 3600)))
        purpose = args.ca_purpose or "manual_issue"
        allowed_hosts = args.ca_allow_host or []
        allowed_ports = []
        for entry in args.ca_allow_port or []:
            try:
                allowed_ports.append(int(entry))
            except (TypeError, ValueError):
                continue
        cert, reason = ca.issue(
            CertRequest(
                subject_id=subject_id,
                role=role,
                scopes=list(scopes),
                ttl_seconds=int(ttl),
                purpose=purpose,
                run_id=args.ca_run_id,
                step=args.ca_step,
                allowed_hosts=list(allowed_hosts),
                allowed_ports=allowed_ports,
            )
        )
        if not cert:
            raise RuntimeError(f"Cert issuance failed: {reason}")
        print(f"[AG-CA] cert_id={cert.cert_id} subject_id={cert.subject_id} expires_at={cert.expires_at}")
        return
    if action == "verify":
        cert_id = args.ca_cert_id
        if not cert_id:
            raise RuntimeError("--ca-cert-id is required for verify.")
        cert, reason = ca.verify(cert_id)
        if not cert:
            raise RuntimeError(f"Cert verify failed: {reason}")
        print(json.dumps(cert.__dict__, ensure_ascii=False, indent=2))
        return
    if action == "revoke":
        cert_id = args.ca_cert_id
        if not cert_id:
            raise RuntimeError("--ca-cert-id is required for revoke.")
        reason = args.ca_reason or "manual_revoke"
        ca.revoke(cert_id, reason)
        print(f"[AG-CA] revoked cert_id={cert_id} reason={reason}")
        return
    if action == "trust":
        subject_id = args.ca_subject_id or str(settings.get("device_id") or "").strip()
        if not subject_id:
            raise RuntimeError("--ca-subject-id is required for trust action.")
        if args.ca_trust_score is not None and args.ca_trust_delta is not None:
            raise RuntimeError("--ca-trust-score and --ca-trust-delta are mutually exclusive.")
        if args.ca_trust_score is not None:
            score = ca.set_trust_score(subject_id, float(args.ca_trust_score))
            print(f"[AG-CA] subject_id={subject_id} trust_score={score} (set)")
            return
        if args.ca_trust_delta is not None:
            score = ca.adjust_trust_score(subject_id, float(args.ca_trust_delta))
            print(f"[AG-CA] subject_id={subject_id} trust_score={score} (adjusted)")
            return
        score = ca.trust_store.get(subject_id, ca.trust_default)
        print(f"[AG-CA] subject_id={subject_id} trust_score={score}")
        return
    raise RuntimeError(f"Unsupported ca-action: {action}")


def _run_rkc_mode(args: argparse.Namespace, config: ChappieConfig) -> None:
    workflow = RKCCurationWorkflow(
        name="rkc_curation",
        config=config,
        save_artifacts=not args.rkc_no_artifacts,
        artifact_dir=Path(args.rkc_artifacts_dir) if args.rkc_artifacts_dir else None,
    )

    rkc_inputs = args.rkc_input or []
    allowed_exts = _parse_extensions(args.rkc_extensions)
    files, errors, skipped = _collect_files(
        rkc_inputs,
        allowed_exts=allowed_exts,
        max_bytes=args.rkc_max_bytes,
    )
    for path in files:
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            errors.append(f"{path}: {exc}")
            continue

        try:
            relative_path = path.relative_to(ROOT)
        except ValueError:
            relative_path = path

        workflow.add_unit(
            unit_id=str(uuid.uuid4()),
            content=content,
            metadata={
                "source": "file",
                "path": str(relative_path),
            },
        )

    inline_units = args.rkc_unit or []
    for index, text in enumerate(inline_units, start=1):
        workflow.add_unit(
            unit_id=f"inline-{index}",
            content=text,
            metadata={"source": "inline"},
        )

    if errors:
        for error in errors:
            print(f"[RKC] {error}", file=sys.stderr)
    if skipped:
        for note in skipped:
            print(f"[RKC] {note}", file=sys.stderr)

    if not workflow.context["queue"]:
        raise RuntimeError("No RKC units provided. Use --rkc-input or --rkc-unit.")

    workflow.start()
    while workflow.state == WorkflowState.RUNNING:
        workflow.step()

    summary = workflow.context.get("summary", {})
    print("[RKC] Summary:", summary)
    if "artifact_path" in workflow.context:
        print(f"[RKC] Artifact saved: {workflow.context['artifact_path']}")


def _serialize_value(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, list):
        return [_serialize_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize_value(item) for key, item in value.items()}
    return value


def _serialize_pipeline_spec(spec: PipelineSpec) -> Dict[str, Any]:
    payload = asdict(spec)
    payload.pop("error_reporter", None)
    payload.pop("recovery_manager", None)
    payload.pop("event_callback", None)
    payload.pop("network_policy", None)
    return _serialize_value(payload)


def _apply_teach_quality_preset(spec: PipelineSpec, preset: Optional[str]) -> None:
    if not preset:
        return
    presets = {
        "default": {
            "teach_quality_min_instruction_chars": 10,
            "teach_quality_min_input_chars": 120,
            "teach_quality_min_output_chars": 60,
            "teach_quality_max_output_chars": 1200,
            "teach_quality_min_bullets": 2,
            "teach_quality_max_bullets": 10,
            "teach_quality_min_overlap": 0.35,
            # Bullet prefixes add a small, deterministic amount of formatting
            # overhead to exact source extraction.  A ratio below 1.0 would
            # reject faithful units before semantic checks can run.
            "teach_quality_max_output_ratio": 1.15,
        },
        "small": {
            "teach_quality_min_instruction_chars": 6,
            "teach_quality_min_input_chars": 40,
            "teach_quality_min_output_chars": 40,
            "teach_quality_max_output_chars": 1600,
            "teach_quality_min_bullets": 1,
            "teach_quality_max_bullets": 12,
            "teach_quality_min_overlap": 0.1,
            "teach_quality_max_output_ratio": 1.2,
        },
        "strict": {
            "teach_quality_min_instruction_chars": 20,
            "teach_quality_min_input_chars": 200,
            "teach_quality_min_output_chars": 100,
            "teach_quality_max_output_chars": 1000,
            "teach_quality_min_bullets": 3,
            "teach_quality_max_bullets": 8,
            "teach_quality_min_overlap": 0.45,
            "teach_quality_max_output_ratio": 1.15,
        },
    }
    values = presets.get(preset)
    if not values:
        return
    for key, value in values.items():
        setattr(spec, key, value)
    spec.teach_quality_preset = preset


def _flag(value: bool) -> str:
    return "[*]" if value else "[ ]"


def _format_optional_int(value: Optional[int]) -> str:
    if value is None:
        return "-"
    try:
        return str(int(value))
    except (TypeError, ValueError):
        return "-"


def _format_optional_float(value: Optional[float]) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.3f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return "-"


def _format_optional_str(value: Optional[str]) -> str:
    if not value:
        return "-"
    text = str(value).strip()
    return text if text else "-"


def _gpu_available(*, use_torch: bool = True, llama_binary: Optional[str] = None) -> bool:
    """Return whether the host exposes a usable GPU.

    A llama.cpp executable can be a CPU-only build. Its mere presence is not
    evidence that CUDA (or any other accelerator) is available, so it must not
    bypass Chappie's GPU-first gate.
    """
    if use_torch:
        try:
            import torch
            return bool(torch.cuda.is_available())
        except Exception:
            return False

    if llama_binary:
        binary = resolve_tool(llama_binary)
        if not binary:
            return False
        try:
            result = subprocess.run(
                [binary, "--list-devices"],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except Exception:
            return False
        output = f"{result.stdout or ''}\n{result.stderr or ''}".upper()
        if "(NONE)" in output:
            return False
        return any(marker in output for marker in ("CUDA", "VULKAN", "METAL", "ROCM", "GPU"))

    # faster-whisper uses CTranslate2 rather than PyTorch.  Probe the actual
    # backend so nvidia-smi visibility cannot authorize a CUDA transcribe run.
    try:
        import ctranslate2

        return int(ctranslate2.get_cuda_device_count()) > 0
    except Exception:
        return False


def _internet_features_enabled(args: argparse.Namespace, settings: Dict[str, Any]) -> bool:
    if bool(settings.get("booster_enable_web", False)):
        return True
    provider = str(settings.get("search_provider", "none") or "none").lower()
    if provider not in {"none", ""}:
        return True
    if args.mode == "llm-download":
        return True
    if args.mode == "llm-pipeline":
        pipeline_provider = str(args.pipeline_search_provider or "").lower()
        if pipeline_provider and pipeline_provider not in {"none", ""}:
            return True
        if bool(args.pipeline_download) or bool(args.pipeline_download_search_results):
            return True
    return False


def _coalesce_value(*values: Any) -> Any:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, list):
            if not value:
                continue
            return list(value)
        return value
    return None


def _coalesce_int(*values: Any) -> Optional[int]:
    for value in values:
        if value is None:
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def _ensure_access_guard(args: argparse.Namespace, settings: Dict[str, Any]) -> None:
    mode = args.access_guard_mode
    if args.access_guard_session:
        mode = "session"
    if args.access_pass:
        os.environ["CHAPPIE_ACCESS_PASS"] = args.access_pass
    ensure_access_guard(
        settings=settings,
        internet_enabled=_internet_features_enabled(args, settings),
        set_passphrase=bool(args.set_access_pass),
        passphrase=args.access_pass,
        mode=mode,
    )


def _should_prompt_run_settings(args: argparse.Namespace) -> bool:
    return sys.stdin.isatty() and not getattr(args, "no_run_settings", False)


def _apply_pipeline_defaults(
    args: argparse.Namespace,
    defaults: Dict[str, Any],
    *,
    force: bool = False,
) -> None:
    mode = str(defaults.get("mode", "lite") or "lite").lower()
    if force or (not args.pipeline_full and not args.pipeline_lite):
        if mode == "full":
            args.pipeline_full = True
            args.pipeline_lite = False
        else:
            args.pipeline_lite = True
            args.pipeline_full = False

    if force or args.pipeline_search_score_mode == "rank":
        score_mode = str(defaults.get("search_score_mode", "") or "").strip().lower()
        if score_mode:
            args.pipeline_search_score_mode = score_mode
    if force or args.pipeline_search_score_min is None:
        score_min = defaults.get("search_score_min")
        if isinstance(score_min, (int, float)):
            args.pipeline_search_score_min = float(score_min)
    if force or args.pipeline_search_score_top_k is None:
        score_top_k = defaults.get("search_score_top_k")
        if isinstance(score_top_k, int):
            args.pipeline_search_score_top_k = score_top_k
    if force or args.pipeline_download_backend == "auto":
        backend = str(defaults.get("download_backend", "") or "").strip().lower()
        if backend in {"auto", "aria2c", "transmission", "qbittorrent"}:
            args.pipeline_download_backend = backend
    if force or not args.pipeline_download_no_wait:
        wait_flag = defaults.get("download_wait")
        if wait_flag is False:
            args.pipeline_download_no_wait = True
    if force or not args.pipeline_train_engine:
        engine = str(defaults.get("train_engine", "") or "").strip().lower()
        if engine:
            args.pipeline_train_engine = engine
    if force:
        args.pipeline_seed = bool(defaults.get("download_seed", False))
    elif not args.pipeline_seed:
        if defaults.get("download_seed", False):
            args.pipeline_seed = True
    if force or args.pipeline_seed_ratio is None:
        ratio = defaults.get("download_seed_ratio")
        if isinstance(ratio, (int, float)):
            args.pipeline_seed_ratio = float(ratio)
    if force or args.pipeline_seed_time_min is None:
        minutes = defaults.get("download_seed_time_min")
        if isinstance(minutes, int):
            args.pipeline_seed_time_min = minutes
    if force or args.pipeline_upload_kbps is None:
        kbps = defaults.get("download_upload_kbps")
        if isinstance(kbps, int):
            args.pipeline_upload_kbps = kbps
    if force or args.pipeline_download_max_bytes is None:
        max_bytes = defaults.get("download_max_bytes")
        if isinstance(max_bytes, int):
            args.pipeline_download_max_bytes = max_bytes
    if force or args.pipeline_download_cache_mode == "off":
        cache_mode = str(defaults.get("download_cache_mode", "") or "").strip().lower()
        if cache_mode:
            args.pipeline_download_cache_mode = cache_mode
    if force or not args.pipeline_download_cache_dir:
        cache_dir = str(defaults.get("download_cache_dir", "") or "").strip()
        if cache_dir:
            args.pipeline_download_cache_dir = cache_dir
    if force or not args.pipeline_auto_verify:
        auto_verify = defaults.get("auto_verify")
        if isinstance(auto_verify, bool):
            args.pipeline_auto_verify = auto_verify
    if force or not args.pipeline_allow_file:
        allow_file = str(defaults.get("allowlist_file", "") or "").strip()
        if allow_file:
            args.pipeline_allow_file = allow_file
    if force or not args.pipeline_deny_file:
        deny_file = str(defaults.get("denylist_file", "") or "").strip()
        if deny_file:
            args.pipeline_deny_file = deny_file
    if force or not args.pipeline_scan_language_map:
        scan_lang_map = str(defaults.get("scan_language_map", "") or "").strip()
        if scan_lang_map:
            args.pipeline_scan_language_map = scan_lang_map
    if force or not args.pipeline_scan_language:
        scan_langs = defaults.get("scan_languages")
        if isinstance(scan_langs, str) and scan_langs.strip():
            args.pipeline_scan_language = [scan_langs]
        elif isinstance(scan_langs, list):
            cleaned = [str(item).strip() for item in scan_langs if str(item).strip()]
            if cleaned:
                args.pipeline_scan_language = cleaned
    if force or not args.pipeline_scan_language_include_unknown:
        include_unknown = defaults.get("scan_language_include_unknown")
        if isinstance(include_unknown, bool):
            args.pipeline_scan_language_include_unknown = include_unknown
    if force or not args.pipeline_transmission_host:
        host = str(defaults.get("transmission_host", "") or "").strip()
        if host:
            args.pipeline_transmission_host = host
    if force or args.pipeline_transmission_port is None:
        port = defaults.get("transmission_port")
        if isinstance(port, int):
            args.pipeline_transmission_port = port
    if force or not args.pipeline_transmission_user:
        user = str(defaults.get("transmission_user", "") or "").strip()
        if user:
            args.pipeline_transmission_user = user
    if force or not args.pipeline_transmission_pass:
        password = str(defaults.get("transmission_pass", "") or "").strip()
        if password:
            args.pipeline_transmission_pass = password

    if force:
        args.pipeline_transcribe = bool(defaults.get("transcribe", False))
    elif not args.pipeline_transcribe:
        args.pipeline_transcribe = bool(defaults.get("transcribe", False))
    if force or args.pipeline_transcribe_engine == "auto":
        engine = str(defaults.get("transcribe_engine", "") or "").strip().lower()
        if engine:
            args.pipeline_transcribe_engine = engine
    if force or args.pipeline_transcribe_device == "auto":
        device = str(defaults.get("transcribe_device", "") or "").strip().lower()
        if device in {"auto", "cpu", "cuda"}:
            args.pipeline_transcribe_device = device
    if force or args.pipeline_transcribe_faster_whisper_batch_size == 0:
        batch_size = defaults.get("transcribe_faster_whisper_batch_size")
        if isinstance(batch_size, int) and batch_size > 0:
            args.pipeline_transcribe_faster_whisper_batch_size = batch_size
    if force or args.pipeline_transcribe_faster_whisper_beam_size == 0:
        beam_size = defaults.get("transcribe_faster_whisper_beam_size")
        if isinstance(beam_size, int) and beam_size > 0:
            args.pipeline_transcribe_faster_whisper_beam_size = beam_size
    if force or not args.pipeline_transcribe_faster_whisper_compute_type:
        compute_type = str(defaults.get("transcribe_faster_whisper_compute_type", "") or "").strip()
        if compute_type:
            args.pipeline_transcribe_faster_whisper_compute_type = compute_type
    if force or args.pipeline_transcribe_faster_whisper_cpu_threads == 0:
        cpu_threads = defaults.get("transcribe_faster_whisper_cpu_threads")
        if isinstance(cpu_threads, int) and cpu_threads > 0:
            args.pipeline_transcribe_faster_whisper_cpu_threads = cpu_threads
    if force and defaults.get("transcribe_faster_whisper_vad_filter", False):
        args.pipeline_transcribe_faster_whisper_vad_filter = True
    elif not args.pipeline_transcribe_faster_whisper_vad_filter:
        if defaults.get("transcribe_faster_whisper_vad_filter", False):
            args.pipeline_transcribe_faster_whisper_vad_filter = True
    if force:
        args.pipeline_transcribe_auto_tune = bool(defaults.get("transcribe_auto_tune", False))
    elif args.pipeline_transcribe_auto_tune is None:
        if defaults.get("transcribe_auto_tune", False):
            args.pipeline_transcribe_auto_tune = True
    if force:
        args.pipeline_transcribe_auto_language = bool(defaults.get("transcribe_auto_language", False))
    elif not args.pipeline_transcribe_auto_language:
        if defaults.get("transcribe_auto_language", False):
            args.pipeline_transcribe_auto_language = True
    if force or not args.pipeline_transcribe_language:
        lang = str(defaults.get("transcribe_language", "") or "").strip()
        args.pipeline_transcribe_language = lang if (force or lang) else args.pipeline_transcribe_language
    if force or not args.pipeline_transcribe_language_order:
        order = defaults.get("transcribe_language_order")
        if isinstance(order, str) and order.strip():
            args.pipeline_transcribe_language_order = [order]
        elif isinstance(order, list):
            cleaned = [str(item).strip() for item in order if str(item).strip()]
            if cleaned:
                args.pipeline_transcribe_language_order = cleaned
    if force or not args.pipeline_transcribe_quality_preset:
        preset = str(defaults.get("transcribe_quality_preset", "") or "").strip().lower()
        if preset in {"auto", "balanced", "high-accuracy", "max-accuracy"}:
            args.pipeline_transcribe_quality_preset = preset
    if force or args.pipeline_transcribe_prefer_subtitles is None:
        prefer = defaults.get("transcribe_prefer_subtitles")
        if isinstance(prefer, bool):
            args.pipeline_transcribe_prefer_subtitles = prefer
    if force or args.pipeline_transcribe_subtitle_min_chars is None:
        min_chars = defaults.get("transcribe_subtitle_min_chars")
        if isinstance(min_chars, int) and min_chars > 0:
            args.pipeline_transcribe_subtitle_min_chars = min_chars
    if force or not args.pipeline_transcribe_subtitle_policy:
        policy = str(defaults.get("transcribe_subtitle_policy", "") or "").strip().lower()
        if policy in {"off", "prefer", "require"}:
            args.pipeline_transcribe_subtitle_policy = policy
    if force or not args.pipeline_transcribe_subtitle_quality_check:
        quality_check = defaults.get("transcribe_subtitle_quality_check")
        if isinstance(quality_check, bool) and quality_check:
            args.pipeline_transcribe_subtitle_quality_check = True
    if force or args.pipeline_transcribe_subtitle_min_words is None:
        min_words = defaults.get("transcribe_subtitle_min_words")
        if isinstance(min_words, int) and min_words >= 0:
            args.pipeline_transcribe_subtitle_min_words = min_words
    if force or args.pipeline_transcribe_subtitle_min_alnum_ratio is None:
        min_ratio = defaults.get("transcribe_subtitle_min_alnum_ratio")
        if isinstance(min_ratio, (int, float)) and min_ratio >= 0:
            args.pipeline_transcribe_subtitle_min_alnum_ratio = float(min_ratio)
    if force or args.pipeline_transcribe_subtitle_max_repeat_line_ratio is None:
        max_repeat = defaults.get("transcribe_subtitle_max_repeat_line_ratio")
        if isinstance(max_repeat, (int, float)) and max_repeat >= 0:
            args.pipeline_transcribe_subtitle_max_repeat_line_ratio = float(max_repeat)
    if force or not args.pipeline_transcribe_subtitle_audit:
        audit = defaults.get("transcribe_subtitle_audit")
        if isinstance(audit, bool) and audit:
            args.pipeline_transcribe_subtitle_audit = True
    if force or args.pipeline_transcribe_subtitle_audit_threshold is None:
        threshold = defaults.get("transcribe_subtitle_audit_threshold")
        if isinstance(threshold, (int, float)) and threshold > 0:
            args.pipeline_transcribe_subtitle_audit_threshold = float(threshold)
    if force or not args.pipeline_transcribe_subtitle_audit_output:
        audit_output = str(defaults.get("transcribe_subtitle_audit_output", "") or "").strip()
        if audit_output:
            args.pipeline_transcribe_subtitle_audit_output = audit_output
    if force or not args.pipeline_transcribe_subtitle_audit_fallback:
        audit_fallback = defaults.get("transcribe_subtitle_audit_fallback")
        if isinstance(audit_fallback, bool) and audit_fallback:
            args.pipeline_transcribe_subtitle_audit_fallback = True
    if force or not args.pipeline_transcribe_subtitle_missing_path:
        missing_path = str(defaults.get("transcribe_subtitle_missing_path", "") or "").strip()
        if missing_path:
            args.pipeline_transcribe_subtitle_missing_path = missing_path
    if force:
        args.pipeline_transcribe_ocr_pdf = bool(defaults.get("transcribe_ocr_pdf", False))
    elif not args.pipeline_transcribe_ocr_pdf:
        if defaults.get("transcribe_ocr_pdf", False):
            args.pipeline_transcribe_ocr_pdf = True
    if force or args.pipeline_transcribe_ocr_lang == "eng":
        ocr_lang = str(defaults.get("transcribe_ocr_lang", "") or "").strip()
        if ocr_lang:
            args.pipeline_transcribe_ocr_lang = ocr_lang
    if force or args.pipeline_transcribe_ocr_engine == "tesseract":
        ocr_engine = str(defaults.get("transcribe_ocr_engine", "") or "").strip().lower()
        if ocr_engine:
            args.pipeline_transcribe_ocr_engine = ocr_engine
    if force or not args.pipeline_transcribe_ocr_policy:
        ocr_policy = str(defaults.get("transcribe_ocr_policy", "") or "").strip().lower()
        if ocr_policy in {"off", "fallback", "heuristic", "force"}:
            args.pipeline_transcribe_ocr_policy = ocr_policy
    if force or not args.pipeline_source:
        source = str(defaults.get("pipeline_source", "") or "").strip()
        if source:
            args.pipeline_source = [source]
    if force or args.pipeline_auto_batch is None:
        auto_batch = defaults.get("auto_batch")
        if isinstance(auto_batch, bool):
            args.pipeline_auto_batch = auto_batch
    if force or args.pipeline_auto_batch_threshold_gb is None:
        threshold = defaults.get("auto_batch_threshold_gb")
        if isinstance(threshold, (int, float)):
            args.pipeline_auto_batch_threshold_gb = float(threshold)
    if force or args.pipeline_auto_batch_target_gb is None:
        target = defaults.get("auto_batch_target_gb")
        if isinstance(target, (int, float)):
            args.pipeline_auto_batch_target_gb = float(target)
    if force or not args.pipeline_auto_batch_inbox_root:
        inbox_root = str(defaults.get("auto_batch_inbox_root", "") or "").strip()
        if inbox_root:
            args.pipeline_auto_batch_inbox_root = inbox_root
    if force or not args.pipeline_auto_batch_mode:
        mode = str(defaults.get("auto_batch_mode", "") or "").strip().lower()
        if mode in {"copy", "move", "symlink"}:
            args.pipeline_auto_batch_mode = mode
    if force or args.pipeline_auto_batch_max_batches is None:
        max_batches = defaults.get("auto_batch_max_batches")
        if isinstance(max_batches, int):
            args.pipeline_auto_batch_max_batches = max_batches
    if force:
        args.pipeline_transcribe_pdf_images = bool(defaults.get("transcribe_pdf_images", False))
    elif not args.pipeline_transcribe_pdf_images:
        if defaults.get("transcribe_pdf_images", False):
            args.pipeline_transcribe_pdf_images = True
    if force or not args.pipeline_transcribe_pdf_images_dir:
        pdf_dir = str(defaults.get("transcribe_pdf_images_dir", "") or "").strip()
        if force or pdf_dir:
            args.pipeline_transcribe_pdf_images_dir = pdf_dir
    if force:
        args.pipeline_fast_transcribe_preextract = bool(defaults.get("fast_transcribe_preextract", False))
    elif args.pipeline_fast_transcribe_preextract is None:
        if defaults.get("fast_transcribe_preextract", False):
            args.pipeline_fast_transcribe_preextract = True
    if force or args.pipeline_fast_transcribe_preextract_workers == 2:
        workers = defaults.get("fast_transcribe_preextract_workers")
        if isinstance(workers, int) and workers > 0:
            args.pipeline_fast_transcribe_preextract_workers = workers
    if force or args.pipeline_fast_transcribe_preextract_hwaccel == "auto":
        hwaccel = str(defaults.get("fast_transcribe_preextract_hwaccel", "") or "").strip().lower()
        if hwaccel in {"auto", "none", "cuda"}:
            args.pipeline_fast_transcribe_preextract_hwaccel = hwaccel
    if force:
        args.pipeline_fast_transcribe_preextract_keep = bool(
            defaults.get("fast_transcribe_preextract_keep", False)
        )
    elif not args.pipeline_fast_transcribe_preextract_keep:
        if defaults.get("fast_transcribe_preextract_keep", False):
            args.pipeline_fast_transcribe_preextract_keep = True
    if force:
        args.pipeline_fast_transcribe_preextract_allow_fallback = bool(
            defaults.get("fast_transcribe_preextract_allow_fallback", False)
        )
    elif not args.pipeline_fast_transcribe_preextract_allow_fallback:
        if defaults.get("fast_transcribe_preextract_allow_fallback", False):
            args.pipeline_fast_transcribe_preextract_allow_fallback = True
    if force or not args.pipeline_fast_transcribe_preextract_dir:
        preextract_dir = str(defaults.get("fast_transcribe_preextract_dir", "") or "").strip()
        if force or preextract_dir:
            args.pipeline_fast_transcribe_preextract_dir = preextract_dir
    if force or not args.pipeline_chunk_engine:
        chunk_engine = str(defaults.get("chunk_engine", "rust") or "rust").strip().lower()
        if chunk_engine in {"python", "rust"}:
            args.pipeline_chunk_engine = chunk_engine
    if force or not args.pipeline_chunk_engine_bin:
        chunk_bin = str(defaults.get("chunk_engine_bin", "") or "").strip()
        if chunk_bin:
            args.pipeline_chunk_engine_bin = chunk_bin
    if force or not args.pipeline_chunk_tokenizer_json:
        tokenizer_json = str(defaults.get("chunk_tokenizer_json", "") or "").strip()
        if tokenizer_json:
            args.pipeline_chunk_tokenizer_json = tokenizer_json
    if force or args.pipeline_code_max_lines is None:
        value = defaults.get("code_max_lines")
        if isinstance(value, int) and value > 0:
            args.pipeline_code_max_lines = value
    if force or args.pipeline_code_overlap_lines is None:
        value = defaults.get("code_overlap_lines")
        if isinstance(value, int) and value >= 0:
            args.pipeline_code_overlap_lines = value
    if force or not args.pipeline_dedup_engine:
        dedup_engine = str(defaults.get("dedup_engine", "rust") or "rust").strip().lower()
        if dedup_engine in {"python", "rust"}:
            args.pipeline_dedup_engine = dedup_engine
    if force or not args.pipeline_dedup_engine_bin:
        dedup_bin = str(defaults.get("dedup_engine_bin", "") or "").strip()
        if dedup_bin:
            args.pipeline_dedup_engine_bin = dedup_bin
    if force:
        args.pipeline_parquet_mirror = bool(defaults.get("parquet_mirror", False))
    elif not args.pipeline_parquet_mirror:
        if defaults.get("parquet_mirror", False):
            args.pipeline_parquet_mirror = True
    if force or not args.pipeline_parquet_dir:
        parquet_dir = str(defaults.get("parquet_mirror_dir", "") or "").strip()
        if parquet_dir:
            args.pipeline_parquet_dir = parquet_dir
    if force or args.pipeline_performance_preset == "auto":
        preset = str(defaults.get("performance_preset", "") or "").strip().lower()
        if preset in {"balanced", "max-performance", "auto"}:
            args.pipeline_performance_preset = preset
    if force or args.pipeline_performance_large_threshold is None:
        threshold = defaults.get("performance_large_run_threshold")
        if isinstance(threshold, int):
            args.pipeline_performance_large_threshold = threshold
    if force or args.pipeline_progressive is None:
        progressive = defaults.get("progressive_enabled")
        if isinstance(progressive, bool):
            args.pipeline_progressive = progressive
    if force or args.pipeline_auto_deny is None:
        auto_deny = defaults.get("auto_denylist")
        if isinstance(auto_deny, bool):
            args.pipeline_auto_deny = auto_deny

    if force:
        args.pipeline_quality = bool(defaults.get("quality", False))
    elif not args.pipeline_quality:
        args.pipeline_quality = bool(defaults.get("quality", False))
    if force or args.pipeline_quality_min_chars == 200:
        min_chars = defaults.get("quality_min_chars")
        if isinstance(min_chars, int):
            args.pipeline_quality_min_chars = min_chars
    if force or args.pipeline_quality_max_chars == 4000:
        max_chars = defaults.get("quality_max_chars")
        if isinstance(max_chars, int):
            args.pipeline_quality_max_chars = max_chars
    if force or not args.pipeline_quality_lang:
        lang = str(defaults.get("quality_lang", "") or "").strip()
        args.pipeline_quality_lang = lang if (force or lang) else args.pipeline_quality_lang
    if force:
        args.pipeline_quality_keywords_from_dataset = bool(
            defaults.get("quality_keywords_from_dataset", False)
        )
    elif not args.pipeline_quality_keywords_from_dataset:
        if defaults.get("quality_keywords_from_dataset", False):
            args.pipeline_quality_keywords_from_dataset = True
    if force or args.pipeline_quality_keyword_field == "keywords":
        field = str(defaults.get("quality_keyword_field", "") or "").strip()
        if field:
            args.pipeline_quality_keyword_field = field
    if force or args.pipeline_quality_keyword_min_hits == 1:
        min_hits = defaults.get("quality_keyword_min_hits")
        if isinstance(min_hits, int):
            args.pipeline_quality_keyword_min_hits = min_hits

    if force:
        args.pipeline_evaluate = bool(defaults.get("evaluate", False))
    elif not args.pipeline_evaluate:
        args.pipeline_evaluate = bool(defaults.get("evaluate", False))
    if force:
        max_records = defaults.get("eval_max_records")
        args.pipeline_eval_max_records = max_records if isinstance(max_records, int) else None
    elif args.pipeline_eval_max_records is None:
        max_records = defaults.get("eval_max_records")
        if isinstance(max_records, int):
            args.pipeline_eval_max_records = max_records

    if not args.pipeline_train_real:
        if force:
            args.pipeline_train_stub = bool(defaults.get("train_stub", False))
        elif not args.pipeline_train_stub:
            args.pipeline_train_stub = bool(defaults.get("train_stub", False))
    if force or not args.pipeline_train_model_id:
        train_model_id = str(defaults.get("train_model_id", "") or "").strip()
        if train_model_id:
            args.pipeline_train_model_id = train_model_id
    if force or not args.pipeline_train_allow_download:
        if defaults.get("train_allow_download", False):
            args.pipeline_train_allow_download = True
    # ``train_args`` in the settings are engine-specific (the bundled
    # curriculum preset contains Unsloth flags).  Do not inject them into a
    # lightweight stub or a user-supplied script: those entry points have a
    # smaller/different argparse contract and should remain usable for local
    # smoke tests and offline runs.
    explicit_train_engine = bool(
        getattr(args, "_pipeline_train_engine_explicit", False)
    )
    lightweight_training = str(args.pipeline_train_engine or "").strip().lower() in {
        "stub",
        "nemo",
    }
    if (
        args.pipeline_lite
        and not explicit_train_engine
        and not args.pipeline_train_real
        and not args.pipeline_train_script
    ):
        lightweight_training = True
    custom_training_script = bool(args.pipeline_train_script)
    if (
        (force or not args.pipeline_train_arg)
        and not args.pipeline_train_stub
        and not lightweight_training
        and not custom_training_script
    ):
        train_args = defaults.get("train_args")
        if isinstance(train_args, str) and train_args.strip():
            args.pipeline_train_arg = [train_args.strip()]
        elif isinstance(train_args, list):
            cleaned = [str(item).strip() for item in train_args if str(item).strip()]
            if cleaned:
                args.pipeline_train_arg = cleaned

    if force:
        args.pipeline_teach_llm = bool(defaults.get("teach_llm", False))
    elif not args.pipeline_teach_llm:
        args.pipeline_teach_llm = bool(defaults.get("teach_llm", False))
    if force or args.pipeline_teach_llm_thinking_mode == "fast":
        thinking_mode = str(defaults.get("teach_llm_thinking_mode", "") or "").strip().lower()
        if thinking_mode:
            args.pipeline_teach_llm_thinking_mode = thinking_mode
    if force or args.pipeline_teach_llm_boost_mode == "auto":
        boost_mode = str(defaults.get("teach_llm_boost_mode", "") or "").strip().lower()
        if boost_mode:
            args.pipeline_teach_llm_boost_mode = boost_mode
    if force:
        max_tokens = defaults.get("teach_llm_max_tokens")
        args.pipeline_teach_llm_max_tokens = max_tokens if isinstance(max_tokens, int) else None
    elif args.pipeline_teach_llm_max_tokens is None:
        max_tokens = defaults.get("teach_llm_max_tokens")
        if isinstance(max_tokens, int):
            args.pipeline_teach_llm_max_tokens = max_tokens
    if force:
        max_chars = defaults.get("teach_llm_max_output_chars")
        args.pipeline_teach_llm_max_output_chars = max_chars if isinstance(max_chars, int) else None
    elif args.pipeline_teach_llm_max_output_chars is None:
        max_chars = defaults.get("teach_llm_max_output_chars")
        if isinstance(max_chars, int):
            args.pipeline_teach_llm_max_output_chars = max_chars
    if force:
        args.pipeline_teach_llm_require_quote = bool(defaults.get("teach_llm_require_quote", True))
    elif args.pipeline_teach_llm_require_quote is None:
        args.pipeline_teach_llm_require_quote = bool(defaults.get("teach_llm_require_quote", True))
    if force or args.pipeline_teach_llm_quote_min_words == 4:
        quote_min = defaults.get("teach_llm_quote_min_words")
        if isinstance(quote_min, int) and quote_min > 0:
            args.pipeline_teach_llm_quote_min_words = quote_min
    if force or args.pipeline_teach_llm_max_retries == 2:
        max_retries = defaults.get("teach_llm_max_retries")
        if isinstance(max_retries, int) and max_retries >= 0:
            args.pipeline_teach_llm_max_retries = max_retries

    if force or args.pipeline_teach_quality is None:
        if "teach_quality" in defaults:
            args.pipeline_teach_quality = bool(defaults.get("teach_quality", False))
    if force or not args.pipeline_teach_quality_preset:
        preset = str(defaults.get("teach_quality_preset", "") or "").strip().lower()
        if preset in {"small", "default", "strict"}:
            args.pipeline_teach_quality_preset = preset

    if not args.pipeline_no_rkc:
        if force:
            args.pipeline_rkc = bool(defaults.get("rkc", False))
        elif not args.pipeline_rkc:
            if defaults.get("rkc", False):
                args.pipeline_rkc = True

    if force or args.pipeline_curriculum is None:
        if "curriculum" in defaults:
            args.pipeline_curriculum = bool(defaults.get("curriculum", True))


def _gb_to_bytes(value: Optional[float]) -> int:
    if value is None:
        return 0
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return 0
    if parsed <= 0:
        return 0
    return int(parsed * 1024 * 1024 * 1024)


def _scan_source_stats(sources: List[Path]) -> Tuple[int, int, int]:
    total_files = 0
    total_bytes = 0
    largest_file = 0
    for source in sources:
        if not source.exists():
            continue
        if source.is_file():
            try:
                size = source.stat().st_size
            except Exception:
                size = 0
            total_files += 1
            total_bytes += size
            if size > largest_file:
                largest_file = size
            continue
        if not source.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(source):
            dirnames[:] = [d for d in dirnames if d.lower() not in AUTO_BATCH_SKIP_DIRS]
            for name in filenames:
                path = Path(dirpath) / name
                try:
                    size = path.stat().st_size
                except Exception:
                    size = 0
                total_files += 1
                total_bytes += size
                if size > largest_file:
                    largest_file = size
    return total_files, total_bytes, largest_file


def _compute_auto_batch_plan(
    total_files: int,
    total_bytes: int,
    largest_file: int,
    *,
    target_gb: Optional[float],
) -> Optional[Dict[str, int]]:
    if total_files <= 0 or total_bytes <= 0:
        return None
    target_bytes = _gb_to_bytes(target_gb)
    if target_bytes > 0:
        desired_batches = max(1, (total_bytes + target_bytes - 1) // target_bytes)
    else:
        desired_batches = total_bytes // AUTO_BATCH_BASE_BYTES
        if desired_batches < AUTO_BATCH_MIN_BATCHES:
            desired_batches = AUTO_BATCH_MIN_BATCHES
        if desired_batches > AUTO_BATCH_MAX_BATCHES:
            desired_batches = AUTO_BATCH_MAX_BATCHES
        target_bytes = (total_bytes + desired_batches - 1) // desired_batches
    if largest_file > target_bytes:
        target_bytes = largest_file
    batch_size = (total_files + desired_batches - 1) // desired_batches
    if batch_size < 1:
        batch_size = 1
    return {
        "batch_size": int(batch_size),
        "max_bytes": int(target_bytes),
        "batches": int(desired_batches),
    }


def _auto_batch_run_id_prefix(args: argparse.Namespace) -> str:
    if args.pipeline_run_id:
        return str(args.pipeline_run_id)
    return datetime.utcnow().strftime("%Y%m%d_%H%M%S")


def _write_auto_batch_plan(
    path: Path,
    *,
    payload: Dict[str, Any],
    language: str,
) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except Exception as exc:
        if language == "de":
            print(f"[Auto-Batch] WARNUNG: Plan konnte nicht gespeichert werden: {exc}")
        else:
            print(f"[Auto-Batch] WARNING: Could not save plan: {exc}")


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except Exception:
        return False
    return True


def _resolve_auto_batch_sources(args: argparse.Namespace) -> List[Path]:
    sources: List[Path] = []
    if args.pipeline_source:
        for item in args.pipeline_source:
            text = str(item or "").strip()
            if not text:
                continue
            path = Path(text).expanduser()
            if path.exists():
                sources.append(path)
    if args.pipeline_inbox:
        inbox = Path(args.pipeline_inbox).expanduser()
        if inbox.exists() and inbox not in sources:
            sources.append(inbox)
    return sources


def _should_auto_batch(args: argparse.Namespace) -> bool:
    if os.environ.get("CHAPPIE_DISABLE_AUTO_BATCH") == "1":
        return False
    if args.pipeline_auto_batch is False:
        return False
    threshold_bytes = _gb_to_bytes(args.pipeline_auto_batch_threshold_gb)
    if threshold_bytes <= 0:
        return False
    return True


def _run_auto_batch_curation(
    args: argparse.Namespace,
    sources: List[Path],
    *,
    config_path: Optional[str],
    plan: Dict[str, Any],
    run_id_prefix: str,
    rkc_enabled: bool,
    language: str,
) -> None:
    script = Path("scripts") / "batch_curation.py"
    cmd = [sys.executable, str(script)]
    for source in sources:
        cmd.extend(["--source", str(source)])
    inbox_root = args.pipeline_auto_batch_inbox_root or "storage/inbox/auto_batches"
    cmd.extend(["--inbox-root", inbox_root])
    mode = args.pipeline_auto_batch_mode or "copy"
    cmd.extend(["--mode", mode])
    cmd.extend(["--batch-size", str(plan["batch_size"])])
    cmd.extend(["--max-bytes", str(plan["max_bytes"])])
    if run_id_prefix:
        cmd.extend(["--run-id-prefix", run_id_prefix])
    if args.pipeline_auto_batch_max_batches and args.pipeline_auto_batch_max_batches > 0:
        cmd.extend(["--max-batches", str(args.pipeline_auto_batch_max_batches)])
    if config_path:
        cmd.extend(["--config", config_path])
    task = args.pipeline_task or "Auto Batch"
    cmd.extend(["--pipeline-task", task])
    if args.pipeline_full:
        cmd.append("--pipeline-full")
    elif args.pipeline_lite:
        cmd.append("--pipeline-lite")
    if args.pipeline_resume:
        cmd.append("--pipeline-resume")
    if args.pipeline_step:
        for step in args.pipeline_step:
            cmd.extend(["--pipeline-step", step])
    if args.pipeline_start_at:
        cmd.extend(["--pipeline-start-at", args.pipeline_start_at])
    if args.pipeline_stop_after:
        cmd.extend(["--pipeline-stop-after", args.pipeline_stop_after])
    if args.allow_cpu:
        cmd.append("--allow-cpu")
    cmd.append("--keep-source")
    if not args.pipeline_transcribe:
        cmd.append("--skip-transcribe")
    if not args.pipeline_transcribe_ocr_pdf:
        cmd.append("--skip-ocr")
    if args.pipeline_transcribe_engine:
        cmd.extend(["--transcribe-engine", args.pipeline_transcribe_engine])
    if args.pipeline_transcribe_model:
        cmd.extend(["--transcribe-model", args.pipeline_transcribe_model])
    if args.pipeline_transcribe_device:
        cmd.extend(["--transcribe-device", args.pipeline_transcribe_device])
    if args.pipeline_transcribe_auto_language:
        cmd.append("--auto-language")
    if args.pipeline_transcribe_ocr_engine:
        cmd.extend(["--ocr-engine", args.pipeline_transcribe_ocr_engine])
    if args.pipeline_transcribe_ocr_lang:
        cmd.extend(["--ocr-lang", args.pipeline_transcribe_ocr_lang])
    if args.pipeline_transcribe_ocr_tessdata:
        cmd.extend(["--ocr-tessdata-prefix", args.pipeline_transcribe_ocr_tessdata])
    if not args.pipeline_quality and not args.pipeline_evaluate:
        cmd.append("--skip-analysis")
    if args.pipeline_teach_llm:
        cmd.append("--teach-llm")
        cmd.extend(["--teach-llm-thinking-mode", args.pipeline_teach_llm_thinking_mode])
        cmd.extend(["--teach-llm-languages", args.pipeline_teach_llm_languages])
        if args.pipeline_teach_llm_provider:
            cmd.extend(["--teach-llm-provider", args.pipeline_teach_llm_provider])
        if args.pipeline_teach_llm_model_path:
            cmd.extend(["--teach-llm-model-path", args.pipeline_teach_llm_model_path])
        if args.pipeline_teach_llm_model_id:
            cmd.extend(["--teach-llm-model-id", args.pipeline_teach_llm_model_id])
        if args.pipeline_teach_llm_max_tokens is not None:
            cmd.extend(["--teach-llm-max-tokens", str(args.pipeline_teach_llm_max_tokens)])
        if args.pipeline_teach_llm_temperature is not None:
            cmd.extend(["--teach-llm-temperature", str(args.pipeline_teach_llm_temperature)])
        if args.pipeline_teach_llm_quantization:
            cmd.extend(["--teach-llm-quantization", args.pipeline_teach_llm_quantization])
        if args.pipeline_teach_llm_max_gpu_memory is not None:
            cmd.extend(["--teach-llm-max-gpu-memory", str(args.pipeline_teach_llm_max_gpu_memory)])
        if args.pipeline_teach_llm_boost_mode:
            cmd.extend(["--teach-llm-boost-mode", args.pipeline_teach_llm_boost_mode])
        if args.pipeline_teach_llm_boost_use_llm:
            cmd.append("--teach-llm-boost-use-llm")
        if args.pipeline_teach_llm_boost_language:
            cmd.extend(["--teach-llm-boost-language", args.pipeline_teach_llm_boost_language])
    if args.pipeline_teach_quality:
        cmd.append("--teach-quality")
    else:
        cmd.append("--no-teach-quality")
    if rkc_enabled:
        cmd.append("--use-rkc")
    else:
        cmd.append("--no-rkc")
    if args.pipeline_curriculum is not None:
        if args.pipeline_curriculum:
            cmd.append("--curriculum")
        else:
            cmd.append("--no-curriculum")
    if args.pipeline_train_real:
        cmd.append("--train-real")
    else:
        cmd.append("--train-stub")
    if args.pipeline_train_allow_download:
        cmd.append("--train-allow-download")
    if args.pipeline_train_model_id:
        # Stub training only records the value as metadata; it must remain
        # usable on machines that do not have the real base model installed.
        if args.pipeline_train_real or args.pipeline_train_script:
            _validate_training_model_id(args.pipeline_train_model_id)
        cmd.extend(["--train-model-id", args.pipeline_train_model_id])
    if args.pipeline_train_output_dir:
        cmd.extend(["--train-output-dir", args.pipeline_train_output_dir])
    if args.pipeline_train_script:
        cmd.extend(["--train-script", args.pipeline_train_script])
    if args.pipeline_train_arg and (args.pipeline_train_real or args.pipeline_train_script):
        for arg in args.pipeline_train_arg:
            cmd.append(f"--train-arg={arg}")
    if args.pipeline_allow:
        for pattern in args.pipeline_allow:
            cmd.extend(["--allow", pattern])
    if args.pipeline_deny:
        for pattern in args.pipeline_deny:
            cmd.extend(["--deny", pattern])
    if args.pipeline_allow_file:
        cmd.extend(["--allow-file", args.pipeline_allow_file])
    if args.pipeline_deny_file:
        cmd.extend(["--deny-file", args.pipeline_deny_file])
    if not (args.pipeline_allow or args.pipeline_allow_file):
        cmd.extend(["--allow", "*"])

    plan_path = Path(inbox_root).expanduser() / f"{run_id_prefix}_auto_batch_plan.json"
    _write_auto_batch_plan(
        plan_path,
        payload={
            "run_id_prefix": run_id_prefix,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "sources": [str(source) for source in sources],
            "total_files": plan.get("total_files"),
            "total_bytes": plan.get("total_bytes"),
            "total_gb": plan.get("total_gb"),
            "largest_file_bytes": plan.get("largest_file"),
            "threshold_gb": args.pipeline_auto_batch_threshold_gb,
            "target_gb": args.pipeline_auto_batch_target_gb,
            "batch_size": plan.get("batch_size"),
            "max_bytes": plan.get("max_bytes"),
            "batches": plan.get("batches"),
            "inbox_root": inbox_root,
            "mode": mode,
        },
        language=language,
    )

    total_gb = plan.get("total_gb")
    if total_gb is None:
        total_gb = 0.0
    if language == "de":
        print(
            "[Auto-Batch] Datenmenge erkannt: "
            f"{total_gb:.2f} GB -> batch_curation wird genutzt "
            f"(batch_size={plan.get('batch_size')} max_bytes={plan.get('max_bytes')})."
        )
    else:
        print(
            "[Auto-Batch] Data size detected: "
            f"{total_gb:.2f} GB -> using batch_curation "
            f"(batch_size={plan.get('batch_size')} max_bytes={plan.get('max_bytes')})."
        )
    subprocess.run(cmd, check=True)


def _apply_pipeline_overrides(spec: PipelineSpec, overrides: Dict[str, Any]) -> Dict[str, Any]:
    applied: Dict[str, Any] = {}
    for key, value in overrides.items():
        if key == "teach_llm_max_new_tokens":
            try:
                spec.teach_llm_max_new_tokens = int(value)
            except (TypeError, ValueError):
                continue
            applied[key] = spec.teach_llm_max_new_tokens
        elif key == "teach_llm_max_output_chars":
            try:
                spec.teach_llm_max_output_chars = int(value)
            except (TypeError, ValueError):
                continue
            applied[key] = spec.teach_llm_max_output_chars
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


def _print_pipeline_settings_summary(args: argparse.Namespace, language: str) -> None:
    mode = "full" if args.pipeline_full else "lite"
    source_text = ", ".join(args.pipeline_source or [])
    scan_langs = ",".join(_split_csv(args.pipeline_scan_language))
    lines = []
    if language == "de":
        lines.append("Pipeline-Settings (Run)")
        lines.append(f"- Mode: {mode}")
        lines.append(f"- Source: {_format_optional_str(source_text)}")
        if args.pipeline_scan_language_map or scan_langs:
            lines.append(
                f"- Scan-Sprache: map={_format_optional_str(args.pipeline_scan_language_map)} | "
                f"filter={_format_optional_str(scan_langs)} | "
                f"include_unknown={_flag(bool(args.pipeline_scan_language_include_unknown))}"
            )
        lines.append(
            f"- Auto-Batch: {_flag(bool(args.pipeline_auto_batch))} | "
            f"threshold_gb={_format_optional_float(args.pipeline_auto_batch_threshold_gb)} | "
            f"target_gb={_format_optional_float(args.pipeline_auto_batch_target_gb)}"
        )
        lines.append(
            f"- Search Score: mode={args.pipeline_search_score_mode} | "
            f"min={_format_optional_float(args.pipeline_search_score_min)} | "
            f"top_k={_format_optional_int(args.pipeline_search_score_top_k)}"
        )
        lines.append(
            f"- Download Backend: {args.pipeline_download_backend} | "
            f"wait={_flag(not args.pipeline_download_no_wait)}"
        )
        lines.append(
            f"- Download Cache: mode={args.pipeline_download_cache_mode} | "
            f"dir={_format_optional_str(args.pipeline_download_cache_dir)}"
        )
        lines.append(
            f"- Seeding: {_flag(bool(args.pipeline_seed))} | "
            f"ratio={_format_optional_float(args.pipeline_seed_ratio)} | "
            f"time_min={_format_optional_int(args.pipeline_seed_time_min)} | "
            f"upload_kbps={_format_optional_int(args.pipeline_upload_kbps)}"
        )
        if args.pipeline_transmission_host or args.pipeline_transmission_port:
            lines.append(
                f"- Transmission RPC: "
                f"{_format_optional_str(args.pipeline_transmission_host)}:"
                f"{_format_optional_int(args.pipeline_transmission_port)}"
            )
        lang_order = _format_optional_str(
            ",".join(args.pipeline_transcribe_language_order or [])
        )
        lines.append(
            f"- Transcribe: {_flag(bool(args.pipeline_transcribe))} | engine={args.pipeline_transcribe_engine} "
            f"| device={args.pipeline_transcribe_device} "
            f"| auto_lang={_flag(bool(args.pipeline_transcribe_auto_language))} "
            f"| auto_tune={_flag(bool(args.pipeline_transcribe_auto_tune))} "
            f"| lang={_format_optional_str(args.pipeline_transcribe_language)} "
            f"| lang_order={lang_order}"
        )
        lines.append(
            f"- Untertitel: policy={_format_optional_str(args.pipeline_transcribe_subtitle_policy)} | "
            f"prefer={_flag(bool(args.pipeline_transcribe_prefer_subtitles))} | "
            f"quality_check={_flag(bool(args.pipeline_transcribe_subtitle_quality_check))} | "
            f"audit={_flag(bool(args.pipeline_transcribe_subtitle_audit))} | "
            f"audit_fallback={_flag(bool(args.pipeline_transcribe_subtitle_audit_fallback))}"
        )
        lines.append(
            f"- OCR Policy: {_format_optional_str(args.pipeline_transcribe_ocr_policy)}"
        )
        lines.append(
            f"- Performance: preset={args.pipeline_performance_preset} | "
            f"large_threshold={_format_optional_int(args.pipeline_performance_large_threshold)}"
        )
        lines.append(f"- Auto denylist: {_flag(bool(args.pipeline_auto_deny))}")
        lines.append(f"- Progressive: {_flag(bool(args.pipeline_progressive))}")
        lines.append(
            f"- OCR PDFs: {_flag(bool(args.pipeline_transcribe_ocr_pdf))} | "
            f"engine={args.pipeline_transcribe_ocr_engine} | "
            f"ocr_lang={args.pipeline_transcribe_ocr_lang}"
        )
        lines.append(
            f"- PDF Bilder: {_flag(bool(args.pipeline_transcribe_pdf_images))} | "
            f"dir={_format_optional_str(args.pipeline_transcribe_pdf_images_dir)}"
        )
        lines.append(
            f"- Quality: {_flag(bool(args.pipeline_quality))} | min={args.pipeline_quality_min_chars} "
            f"| max={args.pipeline_quality_max_chars} | lang={_format_optional_str(args.pipeline_quality_lang)}"
        )
        lines.append(
            f"- Quality Keywords: {_flag(bool(args.pipeline_quality_keywords_from_dataset))} | "
            f"field={_format_optional_str(args.pipeline_quality_keyword_field)} | "
            f"min_hits={_format_optional_int(args.pipeline_quality_keyword_min_hits)}"
        )
        lines.append(
            f"- Evaluate: {_flag(bool(args.pipeline_evaluate))} | "
            f"max_records={_format_optional_int(args.pipeline_eval_max_records)}"
        )
        lines.append(f"- Train Stub: {_flag(bool(args.pipeline_train_stub))}")
        lines.append(f"- Train Allow Download: {_flag(bool(args.pipeline_train_allow_download))}")
        if args.pipeline_train_engine:
            lines.append(f"- Train Engine: {args.pipeline_train_engine}")
        lines.append(
            f"- Teach LLM: {_flag(bool(args.pipeline_teach_llm))} | "
            f"thinking={args.pipeline_teach_llm_thinking_mode} | "
            f"boost={args.pipeline_teach_llm_boost_mode} | "
            f"max_tokens={_format_optional_int(args.pipeline_teach_llm_max_tokens)} | "
            f"max_output_chars={_format_optional_int(args.pipeline_teach_llm_max_output_chars)} | "
            f"require_quote={_flag(bool(args.pipeline_teach_llm_require_quote))} | "
            f"quote_min_words={_format_optional_int(args.pipeline_teach_llm_quote_min_words)} | "
            f"retries={_format_optional_int(args.pipeline_teach_llm_max_retries)}"
        )
        lines.append(f"- RKC Gate: {_flag(bool(args.pipeline_rkc))}")
        lines.append(f"- Curriculum: {_flag(bool(args.pipeline_curriculum))}")
    else:
        lines.append("Pipeline settings (run)")
        lines.append(f"- Mode: {mode}")
        lines.append(f"- Source: {_format_optional_str(source_text)}")
        if args.pipeline_scan_language_map or scan_langs:
            lines.append(
                f"- Scan language: map={_format_optional_str(args.pipeline_scan_language_map)} | "
                f"filter={_format_optional_str(scan_langs)} | "
                f"include_unknown={_flag(bool(args.pipeline_scan_language_include_unknown))}"
            )
        lines.append(
            f"- Auto batch: {_flag(bool(args.pipeline_auto_batch))} | "
            f"threshold_gb={_format_optional_float(args.pipeline_auto_batch_threshold_gb)} | "
            f"target_gb={_format_optional_float(args.pipeline_auto_batch_target_gb)}"
        )
        lines.append(
            f"- Search score: mode={args.pipeline_search_score_mode} | "
            f"min={_format_optional_float(args.pipeline_search_score_min)} | "
            f"top_k={_format_optional_int(args.pipeline_search_score_top_k)}"
        )
        lines.append(
            f"- Download backend: {args.pipeline_download_backend} | "
            f"wait={_flag(not args.pipeline_download_no_wait)}"
        )
        lines.append(
            f"- Download cache: mode={args.pipeline_download_cache_mode} | "
            f"dir={_format_optional_str(args.pipeline_download_cache_dir)}"
        )
        lines.append(
            f"- Seeding: {_flag(bool(args.pipeline_seed))} | "
            f"ratio={_format_optional_float(args.pipeline_seed_ratio)} | "
            f"time_min={_format_optional_int(args.pipeline_seed_time_min)} | "
            f"upload_kbps={_format_optional_int(args.pipeline_upload_kbps)}"
        )
        if args.pipeline_transmission_host or args.pipeline_transmission_port:
            lines.append(
                f"- Transmission RPC: "
                f"{_format_optional_str(args.pipeline_transmission_host)}:"
                f"{_format_optional_int(args.pipeline_transmission_port)}"
            )
        lang_order = _format_optional_str(
            ",".join(args.pipeline_transcribe_language_order or [])
        )
        lines.append(
            f"- Transcribe: {_flag(bool(args.pipeline_transcribe))} | engine={args.pipeline_transcribe_engine} "
            f"| device={args.pipeline_transcribe_device} "
            f"| auto_lang={_flag(bool(args.pipeline_transcribe_auto_language))} "
            f"| auto_tune={_flag(bool(args.pipeline_transcribe_auto_tune))} "
            f"| lang={_format_optional_str(args.pipeline_transcribe_language)} "
            f"| lang_order={lang_order}"
        )
        lines.append(
            f"- Subtitles: policy={_format_optional_str(args.pipeline_transcribe_subtitle_policy)} | "
            f"prefer={_flag(bool(args.pipeline_transcribe_prefer_subtitles))} | "
            f"quality_check={_flag(bool(args.pipeline_transcribe_subtitle_quality_check))} | "
            f"audit={_flag(bool(args.pipeline_transcribe_subtitle_audit))} | "
            f"audit_fallback={_flag(bool(args.pipeline_transcribe_subtitle_audit_fallback))}"
        )
        lines.append(
            f"- OCR policy: {_format_optional_str(args.pipeline_transcribe_ocr_policy)}"
        )
        lines.append(
            f"- Performance: preset={args.pipeline_performance_preset} | "
            f"large_threshold={_format_optional_int(args.pipeline_performance_large_threshold)}"
        )
        lines.append(f"- Auto denylist: {_flag(bool(args.pipeline_auto_deny))}")
        lines.append(f"- Progressive: {_flag(bool(args.pipeline_progressive))}")
        lines.append(
            f"- OCR PDFs: {_flag(bool(args.pipeline_transcribe_ocr_pdf))} | "
            f"engine={args.pipeline_transcribe_ocr_engine} | "
            f"ocr_lang={args.pipeline_transcribe_ocr_lang}"
        )
        lines.append(
            f"- PDF images: {_flag(bool(args.pipeline_transcribe_pdf_images))} | "
            f"dir={_format_optional_str(args.pipeline_transcribe_pdf_images_dir)}"
        )
        lines.append(
            f"- Quality: {_flag(bool(args.pipeline_quality))} | min={args.pipeline_quality_min_chars} "
            f"| max={args.pipeline_quality_max_chars} | lang={_format_optional_str(args.pipeline_quality_lang)}"
        )
        lines.append(
            f"- Quality keywords: {_flag(bool(args.pipeline_quality_keywords_from_dataset))} | "
            f"field={_format_optional_str(args.pipeline_quality_keyword_field)} | "
            f"min_hits={_format_optional_int(args.pipeline_quality_keyword_min_hits)}"
        )
        lines.append(
            f"- Evaluate: {_flag(bool(args.pipeline_evaluate))} | "
            f"max_records={_format_optional_int(args.pipeline_eval_max_records)}"
        )
        lines.append(f"- Train stub: {_flag(bool(args.pipeline_train_stub))}")
        lines.append(f"- Train allow download: {_flag(bool(args.pipeline_train_allow_download))}")
        if args.pipeline_train_engine:
            lines.append(f"- Train engine: {args.pipeline_train_engine}")
        lines.append(
            f"- Teach LLM: {_flag(bool(args.pipeline_teach_llm))} | "
            f"thinking={args.pipeline_teach_llm_thinking_mode} | "
            f"boost={args.pipeline_teach_llm_boost_mode} | "
            f"max_tokens={_format_optional_int(args.pipeline_teach_llm_max_tokens)} | "
            f"max_output_chars={_format_optional_int(args.pipeline_teach_llm_max_output_chars)} | "
            f"require_quote={_flag(bool(args.pipeline_teach_llm_require_quote))} | "
            f"quote_min_words={_format_optional_int(args.pipeline_teach_llm_quote_min_words)} | "
            f"retries={_format_optional_int(args.pipeline_teach_llm_max_retries)}"
        )
        lines.append(f"- RKC gate: {_flag(bool(args.pipeline_rkc))}")
        lines.append(f"- Curriculum: {_flag(bool(args.pipeline_curriculum))}")
    print("\n".join(lines))


def _edit_pipeline_defaults(defaults: Dict[str, Any], language: str) -> Dict[str, Any]:
    pending = dict(defaults)
    while True:
        mode = str(pending.get("mode", "lite") or "lite").lower()
        if mode not in {"lite", "full"}:
            mode = "lite"
        score_mode = str(pending.get("search_score_mode", "rank") or "rank").lower()
        if score_mode not in {
            "off",
            "rank",
            "filter",
            "topk",
            "rank+filter",
            "rank+topk",
            "rank+filter+topk",
            "auto",
        }:
            score_mode = "rank"
        score_min = pending.get("search_score_min", 0.0)
        score_top_k = pending.get("search_score_top_k", 0)
        download_backend = str(pending.get("download_backend", "auto") or "auto").lower()
        if download_backend not in {"auto", "aria2c", "transmission", "qbittorrent"}:
            download_backend = "auto"
        download_wait = bool(pending.get("download_wait", True))
        download_seed = bool(pending.get("download_seed", False))
        download_seed_ratio = pending.get("download_seed_ratio", 0.02)
        download_seed_time = pending.get("download_seed_time_min", 15)
        download_upload_kbps = pending.get("download_upload_kbps", 200)
        download_cache_mode = str(pending.get("download_cache_mode", "off") or "off").lower()
        if download_cache_mode not in {"off", "bridge", "cache"}:
            download_cache_mode = "off"
        download_cache_dir = pending.get("download_cache_dir") or ""
        pipeline_source = str(pending.get("pipeline_source") or "").strip()
        transcribe = bool(pending.get("transcribe", False))
        transcribe_engine = str(pending.get("transcribe_engine", "auto") or "auto").lower()
        transcribe_device = str(pending.get("transcribe_device", "auto") or "auto").lower()
        if transcribe_device not in {"auto", "cpu", "cuda"}:
            transcribe_device = "auto"
        transcribe_auto = bool(pending.get("transcribe_auto_language", False))
        transcribe_lang = pending.get("transcribe_language") or ""
        transcribe_ocr = bool(pending.get("transcribe_ocr_pdf", False))
        transcribe_ocr_lang = pending.get("transcribe_ocr_lang", "eng") or "eng"
        transcribe_pdf_images = bool(pending.get("transcribe_pdf_images", False))
        transcribe_pdf_images_dir = pending.get("transcribe_pdf_images_dir") or ""
        performance_preset = str(pending.get("performance_preset", "auto") or "auto").lower()
        if performance_preset not in {"balanced", "max-performance", "auto"}:
            performance_preset = "auto"
        performance_threshold = pending.get("performance_large_run_threshold", 200)
        progressive = bool(pending.get("progressive_enabled", True))
        quality = bool(pending.get("quality", True))
        quality_min = pending.get("quality_min_chars", 200)
        quality_max = pending.get("quality_max_chars", 4000)
        quality_lang = pending.get("quality_lang") or ""
        quality_keywords_from_dataset = bool(pending.get("quality_keywords_from_dataset", False))
        quality_keyword_field = str(pending.get("quality_keyword_field") or "keywords").strip()
        if not quality_keyword_field:
            quality_keyword_field = "keywords"
        quality_keyword_min_hits = pending.get("quality_keyword_min_hits", 1)
        evaluate = bool(pending.get("evaluate", False))
        eval_max = pending.get("eval_max_records")
        train_stub = bool(pending.get("train_stub", True))
        train_engine = str(pending.get("train_engine", "auto") or "auto").lower()
        teach_llm = bool(pending.get("teach_llm", False))
        teach_thinking = str(pending.get("teach_llm_thinking_mode", "fast") or "fast").lower()
        if teach_thinking not in {"fast", "adaptive", "deep"}:
            teach_thinking = "fast"
        teach_boost = str(pending.get("teach_llm_boost_mode", "auto") or "auto").lower()
        if teach_boost not in {"off", "safe", "full", "auto"}:
            teach_boost = "auto"
        teach_max = pending.get("teach_llm_max_tokens")
        rkc = bool(pending.get("rkc", False))
        curriculum = bool(pending.get("curriculum", True))

        if language == "de":
            print("")
            print("Pipeline Defaults (Edit)")
            print(f"1) Mode: {mode}")
            print(f"2) Search-Score Mode: {score_mode}")
            print(f"3) Search-Score Min: {_format_optional_float(score_min)}")
            print(f"4) Search-Score Top K: {_format_optional_int(score_top_k)}")
            print(f"5) Transcribe: {_flag(transcribe)}")
            print(f"6) Transcribe Engine: {transcribe_engine}")
            print(f"7) Transcribe Device: {transcribe_device}")
            print(f"8) Auto Language: {_flag(transcribe_auto)}")
            print(f"9) Transcribe Language: {_format_optional_str(transcribe_lang)}")
            print(f"10) OCR PDFs: {_flag(transcribe_ocr)}")
            print(f"11) OCR Language: {transcribe_ocr_lang}")
            print(f"12) PDF Bilder: {_flag(transcribe_pdf_images)}")
            print(f"13) PDF Bilder Ordner: {_format_optional_str(transcribe_pdf_images_dir)}")
            print(f"14) Quality Gate: {_flag(quality)}")
            print(f"15) Quality Min Chars: {quality_min}")
            print(f"16) Quality Max Chars: {quality_max}")
            print(f"17) Quality Lang: {_format_optional_str(quality_lang)}")
            print(f"18) Evaluate: {_flag(evaluate)}")
            print(f"19) Eval Max Records: {_format_optional_int(eval_max)}")
            print(f"20) Train Stub: {_flag(train_stub)}")
            print(f"21) Train Engine: {train_engine}")
            print(f"22) Teach LLM: {_flag(teach_llm)}")
            print(f"23) Teach Thinking Mode: {teach_thinking}")
            print(f"24) Teach Boost Mode: {teach_boost}")
            print(f"25) Teach Max Tokens: {_format_optional_int(teach_max)}")
            print(f"26) RKC Gate: {_flag(rkc)}")
            print(f"27) Curriculum: {_flag(curriculum)}")
            print(f"28) Download Backend: {download_backend}")
            print(f"29) Download Wait: {_flag(download_wait)}")
            print(f"30) Seeding: {_flag(download_seed)}")
            print(f"31) Seed Ratio: {_format_optional_float(download_seed_ratio)}")
            print(f"32) Seed Time (min): {_format_optional_int(download_seed_time)}")
            print(f"33) Upload Limit KB/s: {_format_optional_int(download_upload_kbps)}")
            print(f"34) Download Cache Mode: {download_cache_mode}")
            print(f"35) Download Cache Dir: {_format_optional_str(download_cache_dir)}")
            print(f"36) Performance Preset: {performance_preset}")
            print(f"37) Large Run Threshold: {_format_optional_int(performance_threshold)}")
            print(f"38) Progressive Modus: {_flag(progressive)}")
            print(f"39) Quality Keywords (Dataset): {_flag(quality_keywords_from_dataset)}")
            print(f"40) Quality Keyword Field: {quality_keyword_field}")
            print(f"41) Quality Keyword Min Hits: {_format_optional_int(quality_keyword_min_hits)}")
            print(f"42) Pipeline Quelle: {_format_optional_str(pipeline_source)}")
            print("43) Zurueck")
            choice = input("> ").strip()
        else:
            print("")
            print("Pipeline Defaults (edit)")
            print(f"1) Mode: {mode}")
            print(f"2) Search score mode: {score_mode}")
            print(f"3) Search score min: {_format_optional_float(score_min)}")
            print(f"4) Search score top K: {_format_optional_int(score_top_k)}")
            print(f"5) Transcribe: {_flag(transcribe)}")
            print(f"6) Transcribe engine: {transcribe_engine}")
            print(f"7) Transcribe device: {transcribe_device}")
            print(f"8) Auto language: {_flag(transcribe_auto)}")
            print(f"9) Transcribe language: {_format_optional_str(transcribe_lang)}")
            print(f"10) OCR PDFs: {_flag(transcribe_ocr)}")
            print(f"11) OCR language: {transcribe_ocr_lang}")
            print(f"12) PDF images: {_flag(transcribe_pdf_images)}")
            print(f"13) PDF images dir: {_format_optional_str(transcribe_pdf_images_dir)}")
            print(f"14) Quality gate: {_flag(quality)}")
            print(f"15) Quality min chars: {quality_min}")
            print(f"16) Quality max chars: {quality_max}")
            print(f"17) Quality lang: {_format_optional_str(quality_lang)}")
            print(f"18) Evaluate: {_flag(evaluate)}")
            print(f"19) Eval max records: {_format_optional_int(eval_max)}")
            print(f"20) Train stub: {_flag(train_stub)}")
            print(f"21) Train engine: {train_engine}")
            print(f"22) Teach LLM: {_flag(teach_llm)}")
            print(f"23) Teach thinking mode: {teach_thinking}")
            print(f"24) Teach boost mode: {teach_boost}")
            print(f"25) Teach max tokens: {_format_optional_int(teach_max)}")
            print(f"26) RKC gate: {_flag(rkc)}")
            print(f"27) Curriculum: {_flag(curriculum)}")
            print(f"28) Download backend: {download_backend}")
            print(f"29) Download wait: {_flag(download_wait)}")
            print(f"30) Seeding: {_flag(download_seed)}")
            print(f"31) Seed ratio: {_format_optional_float(download_seed_ratio)}")
            print(f"32) Seed time (min): {_format_optional_int(download_seed_time)}")
            print(f"33) Upload limit KB/s: {_format_optional_int(download_upload_kbps)}")
            print(f"34) Download cache mode: {download_cache_mode}")
            print(f"35) Download cache dir: {_format_optional_str(download_cache_dir)}")
            print(f"36) Performance preset: {performance_preset}")
            print(f"37) Large run threshold: {_format_optional_int(performance_threshold)}")
            print(f"38) Progressive mode: {_flag(progressive)}")
            print(f"39) Quality keywords (dataset): {_flag(quality_keywords_from_dataset)}")
            print(f"40) Quality keyword field: {quality_keyword_field}")
            print(f"41) Quality keyword min hits: {_format_optional_int(quality_keyword_min_hits)}")
            print(f"42) Pipeline source: {_format_optional_str(pipeline_source)}")
            print("43) Back")
            choice = input("> ").strip()

        if not choice:
            continue
        if choice == "1":
            pending["mode"] = "full" if mode == "lite" else "lite"
        elif choice == "2":
            value = input(
                "Search score mode (off/rank/filter/topk/rank+filter/rank+topk/rank+filter+topk/auto): "
            ).strip().lower()
            if value in {
                "off",
                "rank",
                "filter",
                "topk",
                "rank+filter",
                "rank+topk",
                "rank+filter+topk",
                "auto",
            }:
                pending["search_score_mode"] = value
        elif choice == "3":
            value = input("Search score min (empty = 0.0): ").strip()
            if value == "":
                pending["search_score_min"] = 0.0
            else:
                try:
                    pending["search_score_min"] = float(value)
                except ValueError:
                    pass
        elif choice == "4":
            value = input("Search score top K (empty = 0): ").strip()
            if value == "":
                pending["search_score_top_k"] = 0
            elif value.isdigit():
                pending["search_score_top_k"] = int(value)
        elif choice == "5":
            pending["transcribe"] = not transcribe
        elif choice == "6":
            value = input("Transcribe engine (auto/whisper/faster-whisper/vosk): ").strip().lower()
            if value in {"auto", "whisper", "faster-whisper", "vosk"}:
                pending["transcribe_engine"] = value
        elif choice == "7":
            value = input("Transcribe device (auto/cpu/cuda): ").strip().lower()
            if value in {"auto", "cpu", "cuda"}:
                pending["transcribe_device"] = value
        elif choice == "8":
            pending["transcribe_auto_language"] = not transcribe_auto
        elif choice == "9":
            value = input("Transcribe language (empty = auto): ").strip()
            pending["transcribe_language"] = value
        elif choice == "10":
            pending["transcribe_ocr_pdf"] = not transcribe_ocr
        elif choice == "11":
            value = input("OCR language (e.g. eng/deu): ").strip()
            if value:
                pending["transcribe_ocr_lang"] = value
        elif choice == "12":
            pending["transcribe_pdf_images"] = not transcribe_pdf_images
        elif choice == "13":
            value = input("PDF images dir (empty = default): ").strip()
            pending["transcribe_pdf_images_dir"] = value
        elif choice == "14":
            pending["quality"] = not quality
        elif choice == "15":
            value = input("Quality min chars: ").strip()
            if value.isdigit():
                pending["quality_min_chars"] = int(value)
        elif choice == "16":
            value = input("Quality max chars: ").strip()
            if value.isdigit():
                pending["quality_max_chars"] = int(value)
        elif choice == "17":
            value = input("Quality lang (empty = auto): ").strip()
            pending["quality_lang"] = value
        elif choice == "18":
            pending["evaluate"] = not evaluate
        elif choice == "19":
            value = input("Eval max records (empty = auto): ").strip()
            pending["eval_max_records"] = int(value) if value.isdigit() else None
        elif choice == "20":
            pending["train_stub"] = not train_stub
        elif choice == "21":
            value = input("Train engine (auto/stub/unsloth/transformers/nemo): ").strip().lower()
            if value in {"auto", "stub", "unsloth", "transformers", "nemo"}:
                pending["train_engine"] = value
        elif choice == "22":
            pending["teach_llm"] = not teach_llm
        elif choice == "23":
            value = input("Teach thinking mode (fast/adaptive/deep): ").strip().lower()
            if value in {"fast", "adaptive", "deep"}:
                pending["teach_llm_thinking_mode"] = value
        elif choice == "24":
            value = input("Teach boost mode (off/safe/full/auto): ").strip().lower()
            if value in {"off", "safe", "full", "auto"}:
                pending["teach_llm_boost_mode"] = value
        elif choice == "25":
            value = input("Teach max tokens (empty = auto): ").strip()
            pending["teach_llm_max_tokens"] = int(value) if value.isdigit() else None
        elif choice == "26":
            pending["rkc"] = not rkc
        elif choice == "27":
            pending["curriculum"] = not curriculum
        elif choice == "28":
            value = input("Download backend (auto/aria2c/transmission/qbittorrent): ").strip().lower()
            if value in {"auto", "aria2c", "transmission", "qbittorrent"}:
                pending["download_backend"] = value
        elif choice == "29":
            pending["download_wait"] = not download_wait
        elif choice == "30":
            pending["download_seed"] = not download_seed
        elif choice == "31":
            value = input("Seed ratio (empty = 0.02): ").strip()
            if value == "":
                pending["download_seed_ratio"] = 0.02
            else:
                try:
                    pending["download_seed_ratio"] = float(value)
                except ValueError:
                    pass
        elif choice == "32":
            value = input("Seed time in minutes (empty = 15): ").strip()
            if value == "":
                pending["download_seed_time_min"] = 15
            elif value.isdigit():
                pending["download_seed_time_min"] = int(value)
        elif choice == "33":
            value = input("Upload limit KB/s (empty = 200): ").strip()
            if value == "":
                pending["download_upload_kbps"] = 200
            elif value.isdigit():
                pending["download_upload_kbps"] = int(value)
        elif choice == "34":
            value = input("Download cache mode (off/bridge): ").strip().lower()
            if value in {"off", "bridge", "cache"}:
                pending["download_cache_mode"] = value
        elif choice == "35":
            value = input("Download cache dir (empty = default): ").strip()
            pending["download_cache_dir"] = value
        elif choice == "36":
            value = input("Performance preset (balanced/max-performance/auto): ").strip().lower()
            if value in {"balanced", "max-performance", "auto"}:
                pending["performance_preset"] = value
        elif choice == "37":
            value = input("Large run threshold (empty = 200): ").strip()
            if value == "":
                pending["performance_large_run_threshold"] = 200
            elif value.isdigit():
                pending["performance_large_run_threshold"] = int(value)
        elif choice == "38":
            pending["progressive_enabled"] = not progressive
        elif choice == "39":
            pending["quality_keywords_from_dataset"] = not quality_keywords_from_dataset
        elif choice == "40":
            value = input("Quality keyword field (empty = keywords): ").strip()
            pending["quality_keyword_field"] = value or "keywords"
        elif choice == "41":
            value = input("Quality keyword min hits (empty = 1): ").strip()
            pending["quality_keyword_min_hits"] = int(value) if value.isdigit() else 1
        elif choice == "42":
            value = input("Pipeline source (empty = none): ").strip()
            pending["pipeline_source"] = value
        elif choice == "43":
            break
    return pending


def _prompt_pipeline_defaults(
    args: argparse.Namespace,
    defaults: Dict[str, Any],
    language: str,
) -> Tuple[Dict[str, Any], bool]:
    if not _should_prompt_run_settings(args):
        return defaults, False

    _print_pipeline_settings_summary(args, language)
    if language == "de":
        prompt = "Run mit diesen Settings? [Enter=weiter, e=edit, s=save, q=abbrechen]: "
    else:
        prompt = "Run with these settings? [Enter=continue, e=edit, s=save, q=quit]: "
    answer = input(prompt).strip().lower()
    if answer in {"q", "quit", "n", "no"}:
        raise SystemExit(0)
    if answer in {"s", "save"}:
        updated = _edit_pipeline_defaults(defaults, language)
        _apply_pipeline_defaults(args, updated, force=True)
        return updated, True
    if answer in {"e", "edit"}:
        updated = _edit_pipeline_defaults(defaults, language)
        _apply_pipeline_defaults(args, updated, force=True)
        return updated, False
    return defaults, False


def _print_workflow_settings_summary(defaults: Dict[str, Any], language: str) -> None:
    auto_boost = bool(defaults.get("auto_boost", True))
    use_tools = bool(defaults.get("use_tools", False))
    thinking_mode = str(defaults.get("thinking_mode", "adaptive") or "adaptive").lower()
    max_tokens = defaults.get("max_thinking_tokens")
    temperature = defaults.get("temperature")
    if language == "de":
        print("Workflow-Settings (Run)")
        print(f"- Auto Boost: {_flag(auto_boost)}")
        print(f"- Tools erlauben: {_flag(use_tools)}")
        print(f"- Thinking Mode: {thinking_mode}")
        print(f"- Max Tokens: {_format_optional_int(max_tokens)}")
        print(f"- Temperatur: {_format_optional_float(temperature)}")
    else:
        print("Workflow settings (run)")
        print(f"- Auto boost: {_flag(auto_boost)}")
        print(f"- Allow tools: {_flag(use_tools)}")
        print(f"- Thinking mode: {thinking_mode}")
        print(f"- Max tokens: {_format_optional_int(max_tokens)}")
        print(f"- Temperature: {_format_optional_float(temperature)}")


def _edit_workflow_defaults(defaults: Dict[str, Any], language: str) -> Dict[str, Any]:
    pending = dict(defaults)
    while True:
        auto_boost = bool(pending.get("auto_boost", True))
        use_tools = bool(pending.get("use_tools", False))
        thinking_mode = str(pending.get("thinking_mode", "adaptive") or "adaptive").lower()
        if thinking_mode not in {"fast", "adaptive", "deep"}:
            thinking_mode = "adaptive"
        max_tokens = pending.get("max_thinking_tokens")
        temperature = pending.get("temperature")

        if language == "de":
            print("")
            print("Workflow Defaults (Edit)")
            print(f"1) Auto Boost: {_flag(auto_boost)}")
            print(f"2) Tools erlauben: {_flag(use_tools)}")
            print(f"3) Thinking Mode: {thinking_mode}")
            print(f"4) Max Tokens: {_format_optional_int(max_tokens)}")
            print(f"5) Temperatur: {_format_optional_float(temperature)}")
            print("6) Zurueck")
            choice = input("> ").strip()
        else:
            print("")
            print("Workflow Defaults (edit)")
            print(f"1) Auto boost: {_flag(auto_boost)}")
            print(f"2) Allow tools: {_flag(use_tools)}")
            print(f"3) Thinking mode: {thinking_mode}")
            print(f"4) Max tokens: {_format_optional_int(max_tokens)}")
            print(f"5) Temperature: {_format_optional_float(temperature)}")
            print("6) Back")
            choice = input("> ").strip()

        if not choice:
            continue
        if choice == "1":
            pending["auto_boost"] = not auto_boost
        elif choice == "2":
            pending["use_tools"] = not use_tools
        elif choice == "3":
            value = input("Thinking mode (fast/adaptive/deep): ").strip().lower()
            if value in {"fast", "adaptive", "deep"}:
                pending["thinking_mode"] = value
        elif choice == "4":
            value = input("Max tokens (empty = auto): ").strip()
            pending["max_thinking_tokens"] = int(value) if value.isdigit() else None
        elif choice == "5":
            value = input("Temperature (empty = auto): ").strip()
            try:
                pending["temperature"] = float(value) if value else None
            except ValueError:
                pending["temperature"] = None
        elif choice == "6":
            break
    return pending


def _prompt_workflow_defaults(
    args: argparse.Namespace,
    defaults: Dict[str, Any],
    language: str,
) -> Tuple[Dict[str, Any], bool]:
    if not _should_prompt_run_settings(args):
        return defaults, False
    _print_workflow_settings_summary(defaults, language)
    if language == "de":
        prompt = "Run mit diesen Settings? [Enter=weiter, e=edit, s=save, q=abbrechen]: "
    else:
        prompt = "Run with these settings? [Enter=continue, e=edit, s=save, q=quit]: "
    answer = input(prompt).strip().lower()
    if answer in {"q", "quit", "n", "no"}:
        raise SystemExit(0)
    if answer in {"s", "save"}:
        updated = _edit_workflow_defaults(defaults, language)
        return updated, True
    if answer in {"e", "edit"}:
        updated = _edit_workflow_defaults(defaults, language)
        return updated, False
    return defaults, False


def _parse_pipeline_presets(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = [item.strip() for item in value.split(",")]
        return [item for item in parts if item]
    if isinstance(value, list):
        names: List[str] = []
        for item in value:
            names.extend(_parse_pipeline_presets(item))
        return names
    return []


def _run_llm_pipeline(
    args: argparse.Namespace,
    config: ChappieConfig,
    *,
    error_reporter: Optional[ErrorReporter] = None,
    recovery_manager: Optional[RecoveryManager] = None,
    benchmark_overrides: Optional[Dict[str, Any]] = None,
    recovery_overrides: Optional[Dict[str, Any]] = None,
    interface_manager: Optional[InterfaceManager] = None,
) -> None:
    spec = PipelineSpec(
        task=args.pipeline_task or "custom-llm",
        search_terms=args.pipeline_search_term or [],
        sources=args.pipeline_source or [],
    )
    spec.error_reporter = error_reporter
    spec.recovery_manager = recovery_manager
    spec.allow_cpu = bool(args.allow_cpu)

    settings = load_settings(SETTINGS_PATH)
    language = normalize_language(settings.get("language", "de"))
    log_router = LogRouter.from_settings(settings)
    network_policy = _build_network_policy(settings, log_router)
    if interface_manager:
        interface_manager.set_status_context("pipeline")
        interface_manager.update_status_payload(_status_payload(config, settings))
        interface_manager.render_to_stdout()
    spec.network_policy = network_policy
    preset_names = []
    preset_names.extend(_parse_pipeline_presets(settings.get("pipeline_preset_default")))
    preset_names.extend(_parse_pipeline_presets(args.pipeline_preset))
    if preset_names:
        presets = get_pipeline_presets(settings)
        unknown = [name for name in preset_names if name not in presets]
        if unknown:
            print(f"[Pipeline] Unknown preset(s) skipped: {', '.join(unknown)}")
        preset_names = [name for name in preset_names if name in presets]
    pipeline_defaults = get_pipeline_defaults(settings, preset=preset_names)
    tokenizer_path_was_explicit = bool(args.pipeline_chunk_tokenizer_json)
    _apply_pipeline_defaults(args, pipeline_defaults)
    if args.pipeline_resume and not args.pipeline_run_id:
        raise RuntimeError("--pipeline-resume requires --pipeline-run-id.")
    if _should_prompt_run_settings(args):
        pipeline_defaults, save_defaults = _prompt_pipeline_defaults(
            args,
            pipeline_defaults,
            language,
        )
        if save_defaults:
            settings["pipeline_defaults"] = pipeline_defaults
            save_settings(settings, SETTINGS_PATH)

    # Older settings can retain a tokenizer path from a previous machine or
    # model layout.  Repair that one narrow case from the already configured
    # local model, without resolving or downloading anything from the network.
    configured_tokenizer = str(args.pipeline_chunk_tokenizer_json or "").strip()
    resolved_tokenizer = _resolve_local_tokenizer_for_config(
        config,
        configured_tokenizer,
        explicit=tokenizer_path_was_explicit,
    )
    if resolved_tokenizer and str(resolved_tokenizer) != configured_tokenizer:
        args.pipeline_chunk_tokenizer_json = str(resolved_tokenizer)
        print(f"[Pipeline] Using local tokenizer: {resolved_tokenizer}")

    auto_batch_sources = _resolve_auto_batch_sources(args)
    if _should_auto_batch(args) and auto_batch_sources:
        inbox_root = Path(
            args.pipeline_auto_batch_inbox_root or "storage/inbox/auto_batches"
        ).expanduser()
        filtered_sources: List[Path] = []
        for source in auto_batch_sources:
            resolved = source.expanduser().resolve()
            if _is_within(resolved, inbox_root):
                continue
            filtered_sources.append(resolved)
        if filtered_sources:
            total_files, total_bytes, largest_file = _scan_source_stats(filtered_sources)
            threshold_bytes = _gb_to_bytes(args.pipeline_auto_batch_threshold_gb)
            if total_bytes >= threshold_bytes:
                plan = _compute_auto_batch_plan(
                    total_files,
                    total_bytes,
                    largest_file,
                    target_gb=args.pipeline_auto_batch_target_gb,
                )
                if plan:
                    plan["total_gb"] = total_bytes / (1024 ** 3)
                    plan["total_files"] = total_files
                    plan["total_bytes"] = total_bytes
                    plan["largest_file"] = largest_file
                    run_id_prefix = _auto_batch_run_id_prefix(args)
                    rkc_enabled = config.rkc.enabled
                    if args.pipeline_no_rkc:
                        rkc_enabled = False
                    elif args.pipeline_rkc:
                        rkc_enabled = True
                    if args.pipeline_search_term or args.pipeline_download or args.pipeline_download_search_results:
                        if language == "de":
                            print(
                                "[Auto-Batch] Hinweis: Search/Download-Flags werden ignoriert; "
                                "auto-batch nutzt nur lokale Quellen."
                            )
                        else:
                            print(
                                "[Auto-Batch] Note: search/download flags are ignored; "
                                "auto-batch uses local sources only."
                            )
                    _run_auto_batch_curation(
                        args,
                        filtered_sources,
                        config_path=args.config,
                        plan=plan,
                        run_id_prefix=run_id_prefix,
                        rkc_enabled=rkc_enabled,
                        language=language,
                    )
                    return
    default_workspace_root = settings.get("pipeline_workspace_root")
    if not args.pipeline_workspace_root and default_workspace_root:
        spec.workspace_root = Path(str(default_workspace_root))

    if args.pipeline_curator_root:
        spec.curator_root = Path(args.pipeline_curator_root)
    if args.pipeline_workspace_root:
        spec.workspace_root = Path(args.pipeline_workspace_root)
    auto_resume = False
    manifest_candidate: Optional[Path] = None
    if args.pipeline_run_id:
        spec.run_id = args.pipeline_run_id
        manifest_candidate = (
            spec.workspace_root.expanduser().resolve()
            / args.pipeline_run_id
            / "pipeline_manifest.json"
        )
    if args.pipeline_inbox:
        spec.inbox_dir = Path(args.pipeline_inbox)
    spec.inbox_only = args.pipeline_inbox_only
    if args.pipeline_resume:
        spec.resume = True
    elif manifest_candidate and manifest_candidate.exists():
        if args.pipeline_no_auto_resume:
            if language == "de":
                print(
                    "WARNUNG: Bestehender Lauf gefunden, Auto-Resume deaktiviert. "
                    "Ausgabe kann ueberschrieben werden."
                )
            else:
                print(
                    "WARNING: Existing run found, auto-resume disabled. Outputs may be overwritten."
                )
        else:
            spec.resume = True
            auto_resume = True
            if language == "de":
                print(f"INFO: Auto-Resume aktiviert (Manifest: {manifest_candidate}).")
            else:
                print(f"INFO: Auto-resume enabled (manifest: {manifest_candidate}).")
    if args.pipeline_no_manifest:
        spec.manifest_enabled = False
    if args.pipeline_manifest_hash_limit:
        spec.manifest_hash_limit_bytes = args.pipeline_manifest_hash_limit
    if args.pipeline_license_note:
        spec.license_notes = list(args.pipeline_license_note)
    if args.pipeline_step:
        spec.steps = args.pipeline_step
    spec.lite_mode = args.pipeline_lite or not args.pipeline_full
    if args.pipeline_start_at:
        spec.start_at = args.pipeline_start_at
    if args.pipeline_stop_after:
        spec.stop_after = args.pipeline_stop_after

    provider = str(args.pipeline_search_provider or "none").lower()
    if provider in {"none", ""} and spec.search_terms:
        provider = str(settings.get("search_provider", "none") or "none").lower()
    if provider in {"qbittorrent_cli", "qb-cli", "qbt"}:
        provider = "qbittorrent-cli"
    if provider in {"ftp_auto", "ftp-discover", "ftp_discover"}:
        provider = "ftp-auto"
    if provider not in {
        "none",
        "searxng",
        "duckduckgo",
        "openweb",
        "qbittorrent",
        "qbittorrent-cli",
        "archie",
        "ftp-auto",
        "ftp",
        "veronica",
        "gopher",
    }:
        provider = "none"
    _, module_enabled = get_search_module(settings, provider)
    if provider not in {"none", ""} and not module_enabled:
        if language == "de":
            print(f"WARNUNG: Search-Modul deaktiviert ({provider}).")
        else:
            print(f"WARNING: Search module disabled ({provider}).")
        provider = "none"
    spec.search_provider = provider
    spec.search_score_mode = args.pipeline_search_score_mode
    if args.pipeline_search_score_min is not None:
        spec.search_score_min = args.pipeline_search_score_min
    if args.pipeline_search_score_top_k is not None:
        spec.search_score_top_k = args.pipeline_search_score_top_k
    spec.search_score_enabled = args.pipeline_search_score_mode not in {"off", "none", "disabled"}
    searx_module, _ = get_search_module(settings, "searxng")
    spec.searx_url = _coalesce_value(args.searx_url, searx_module.get("url"), settings.get("searx_url"))

    qb_module, _ = get_search_module(settings, "qbittorrent")
    spec.qb_url = _coalesce_value(args.qb_url, qb_module.get("url"), settings.get("qb_url"))
    spec.qb_username = _coalesce_value(
        args.qb_username, qb_module.get("username"), settings.get("qb_username")
    )
    spec.qb_password = _coalesce_value(
        args.qb_password, qb_module.get("password"), settings.get("qb_password")
    )
    spec.qb_plugins = _coalesce_value(
        args.qb_plugins, qb_module.get("plugins"), settings.get("qb_plugins")
    ) or "all"
    spec.qb_category = _coalesce_value(
        args.qb_category, qb_module.get("category"), settings.get("qb_category")
    ) or "all"
    qb_download_dir = _coalesce_value(
        args.qb_download_dir, qb_module.get("download_dir"), settings.get("qb_download_dir")
    )
    spec.qb_download_dir = Path(str(qb_download_dir)) if qb_download_dir else None

    qb_cli_module, _ = get_search_module(settings, "qbittorrent-cli")
    spec.qb_cli_command = _coalesce_value(
        args.qb_cli_command, qb_cli_module.get("command"), settings.get("qb_cli_command")
    )
    qb_cli_timeout = _coalesce_int(
        args.qb_cli_timeout, qb_cli_module.get("timeout"), settings.get("qb_cli_timeout")
    )
    if qb_cli_timeout:
        spec.qb_cli_timeout = qb_cli_timeout

    archie_module, _ = get_search_module(settings, "archie")
    spec.archie_url = _coalesce_value(
        args.archie_url, archie_module.get("url"), settings.get("archie_url")
    )
    archie_timeout = _coalesce_int(
        args.archie_timeout, archie_module.get("timeout"), settings.get("archie_timeout")
    )
    if archie_timeout:
        spec.archie_timeout = archie_timeout
    archie_max = _coalesce_int(
        args.archie_max_results,
        archie_module.get("max_results"),
        settings.get("archie_max_results"),
    )
    if archie_max:
        spec.archie_max_results = archie_max

    ftp_module, _ = get_search_module(settings, "ftp")
    ftp_auto_module, _ = get_search_module(settings, "ftp-auto")
    preferred_ftp = ftp_auto_module if provider == "ftp-auto" else ftp_module
    secondary_ftp = ftp_module if provider == "ftp-auto" else ftp_auto_module

    spec.ftp_host = _coalesce_value(
        args.ftp_host,
        preferred_ftp.get("host"),
        secondary_ftp.get("host"),
        settings.get("ftp_host"),
    )
    ftp_port = _coalesce_int(
        args.ftp_port,
        preferred_ftp.get("port"),
        secondary_ftp.get("port"),
        settings.get("ftp_port"),
    )
    if ftp_port:
        spec.ftp_port = ftp_port
    spec.ftp_user = _coalesce_value(
        args.ftp_user,
        preferred_ftp.get("user"),
        secondary_ftp.get("user"),
        settings.get("ftp_user"),
    )
    spec.ftp_password = _coalesce_value(
        args.ftp_password,
        preferred_ftp.get("password"),
        secondary_ftp.get("password"),
        settings.get("ftp_password"),
    )
    ftp_base_dir = _coalesce_value(
        args.ftp_base_dir,
        preferred_ftp.get("base_dir"),
        secondary_ftp.get("base_dir"),
        settings.get("ftp_base_dir"),
    )
    if ftp_base_dir is not None:
        spec.ftp_base_dir = str(ftp_base_dir)
    ftp_max_depth = _coalesce_int(
        args.ftp_max_depth,
        preferred_ftp.get("max_depth"),
        secondary_ftp.get("max_depth"),
        settings.get("ftp_max_depth"),
    )
    if ftp_max_depth is not None:
        spec.ftp_max_depth = ftp_max_depth
    ftp_timeout = _coalesce_int(
        args.ftp_timeout,
        preferred_ftp.get("timeout"),
        secondary_ftp.get("timeout"),
        settings.get("ftp_timeout"),
    )
    if ftp_timeout is not None:
        spec.ftp_timeout = ftp_timeout
    ftp_max_results = _coalesce_int(
        args.ftp_max_results,
        preferred_ftp.get("max_results"),
        secondary_ftp.get("max_results"),
        settings.get("ftp_max_results"),
    )
    if ftp_max_results is not None:
        spec.ftp_max_results = ftp_max_results

    if args.ftp_seed_host:
        spec.ftp_seed_hosts = [str(item).strip() for item in args.ftp_seed_host if str(item).strip()]
    else:
        ftp_seeds = _coalesce_value(
            preferred_ftp.get("seed_hosts"),
            secondary_ftp.get("seed_hosts"),
            settings.get("ftp_seed_hosts"),
        )
        if isinstance(ftp_seeds, list):
            spec.ftp_seed_hosts = [str(item).strip() for item in ftp_seeds if str(item).strip()]

    gopher_module, _ = get_search_module(settings, "gopher")
    spec.gopher_host = _coalesce_value(
        args.gopher_host, gopher_module.get("host"), settings.get("gopher_host")
    )
    gopher_port = _coalesce_int(
        args.gopher_port, gopher_module.get("port"), settings.get("gopher_port")
    )
    if gopher_port:
        spec.gopher_port = gopher_port
    gopher_selector = _coalesce_value(
        args.gopher_selector, gopher_module.get("selector"), settings.get("gopher_selector")
    )
    if gopher_selector is not None:
        spec.gopher_selector = str(gopher_selector)
    gopher_timeout = _coalesce_int(
        args.gopher_timeout, gopher_module.get("timeout"), settings.get("gopher_timeout")
    )
    if gopher_timeout is not None:
        spec.gopher_timeout = gopher_timeout
    gopher_max_results = _coalesce_int(
        args.gopher_max_results,
        gopher_module.get("max_results"),
        settings.get("gopher_max_results"),
    )
    if gopher_max_results is not None:
        spec.gopher_max_results = gopher_max_results
    if args.gopher_seed_host:
        spec.gopher_seed_hosts = [
            str(item).strip() for item in args.gopher_seed_host if str(item).strip()
        ]
    else:
        gopher_seeds = _coalesce_value(
            gopher_module.get("seed_hosts"),
            settings.get("gopher_seed_hosts"),
        )
        if isinstance(gopher_seeds, list):
            spec.gopher_seed_hosts = [
                str(item).strip() for item in gopher_seeds if str(item).strip()
            ]

    veronica_module, _ = get_search_module(settings, "veronica")
    spec.veronica_host = _coalesce_value(
        args.veronica_host, veronica_module.get("host"), settings.get("veronica_host")
    )
    veronica_port = _coalesce_int(
        args.veronica_port, veronica_module.get("port"), settings.get("veronica_port")
    )
    if veronica_port:
        spec.veronica_port = veronica_port
    veronica_selector = _coalesce_value(
        args.veronica_selector,
        veronica_module.get("selector"),
        settings.get("veronica_selector"),
    )
    if veronica_selector is not None:
        spec.veronica_selector = str(veronica_selector)
    veronica_timeout = _coalesce_int(
        args.veronica_timeout, veronica_module.get("timeout"), settings.get("veronica_timeout")
    )
    if veronica_timeout is not None:
        spec.veronica_timeout = veronica_timeout
    veronica_max_results = _coalesce_int(
        args.veronica_max_results,
        veronica_module.get("max_results"),
        settings.get("veronica_max_results"),
    )
    if veronica_max_results is not None:
        spec.veronica_max_results = veronica_max_results
    if args.veronica_seed_host:
        spec.veronica_seed_hosts = [
            str(item).strip() for item in args.veronica_seed_host if str(item).strip()
        ]
    else:
        veronica_seeds = _coalesce_value(
            veronica_module.get("seed_hosts"),
            settings.get("veronica_seed_hosts"),
        )
        if isinstance(veronica_seeds, list):
            spec.veronica_seed_hosts = [
                str(item).strip() for item in veronica_seeds if str(item).strip()
            ]
    spec.allow_torrents = args.pipeline_allow_torrents
    spec.download_enabled = args.pipeline_download
    spec.download_search_results = args.pipeline_download_search_results
    spec.download_backend = args.pipeline_download_backend
    spec.download_wait = not args.pipeline_download_no_wait
    spec.download_seed = bool(args.pipeline_seed)
    if args.pipeline_seed_ratio is not None:
        spec.download_seed_ratio = float(args.pipeline_seed_ratio)
    if args.pipeline_seed_time_min is not None:
        spec.download_seed_time_min = int(args.pipeline_seed_time_min)
    if args.pipeline_upload_kbps is not None:
        spec.download_upload_kbps = int(args.pipeline_upload_kbps)
    spec.transmission_host = args.pipeline_transmission_host
    spec.transmission_port = args.pipeline_transmission_port
    spec.transmission_user = args.pipeline_transmission_user
    spec.transmission_pass = args.pipeline_transmission_pass
    if args.pipeline_download_max_bytes is not None:
        spec.download_max_bytes = args.pipeline_download_max_bytes
    spec.download_cache_mode = args.pipeline_download_cache_mode
    if args.pipeline_download_cache_dir:
        spec.download_cache_dir = Path(args.pipeline_download_cache_dir).expanduser()
    spec.auto_verify = args.pipeline_auto_verify
    spec.operator_curated_sources = bool(args.pipeline_operator_curated)
    if args.pipeline_allow:
        spec.allow_patterns = list(args.pipeline_allow)
    if args.pipeline_deny:
        spec.deny_patterns = list(args.pipeline_deny)
    if args.pipeline_allow_file:
        spec.allowlist_file = Path(args.pipeline_allow_file)
    if args.pipeline_deny_file:
        spec.denylist_file = Path(args.pipeline_deny_file)
    if args.pipeline_scan_language_map:
        spec.scan_language_map = args.pipeline_scan_language_map
    scan_languages = _split_csv(args.pipeline_scan_language)
    if scan_languages:
        spec.scan_languages = scan_languages
    spec.scan_language_include_unknown = bool(args.pipeline_scan_language_include_unknown)
    spec.quality_enabled = args.pipeline_quality
    spec.quality_min_chars = args.pipeline_quality_min_chars
    spec.quality_max_chars = args.pipeline_quality_max_chars
    spec.quality_lang = args.pipeline_quality_lang
    spec.quality_keywords_from_dataset = args.pipeline_quality_keywords_from_dataset
    spec.quality_keyword_field = args.pipeline_quality_keyword_field
    spec.quality_keyword_min_hits = args.pipeline_quality_keyword_min_hits
    # A gold specification is itself an evaluation request.  Requiring users
    # to repeat --pipeline-evaluate made a supplied gold gate silently inert.
    spec.evaluation_enabled = bool(args.pipeline_evaluate or args.pipeline_teaching_gold)
    if args.pipeline_eval_max_records:
        spec.evaluation_max_records = args.pipeline_eval_max_records
    if args.pipeline_teaching_gold:
        spec.teaching_gold_path = Path(args.pipeline_teaching_gold).expanduser()
    if args.pipeline_teaching_gold_manual_review:
        spec.teaching_gold_manual_review_path = Path(
            args.pipeline_teaching_gold_manual_review
        ).expanduser()
    spec.transcribe_enabled = args.pipeline_transcribe
    spec.transcribe_engine = args.pipeline_transcribe_engine
    spec.transcribe_model = args.pipeline_transcribe_model
    spec.transcribe_language = args.pipeline_transcribe_language
    spec.transcribe_quality_preset = args.pipeline_transcribe_quality_preset or "balanced"
    spec.transcribe_prefer_subtitles = bool(args.pipeline_transcribe_prefer_subtitles)
    if args.pipeline_transcribe_subtitle_policy:
        spec.transcribe_subtitle_policy = args.pipeline_transcribe_subtitle_policy
    spec.transcribe_subtitle_quality_check = bool(
        args.pipeline_transcribe_subtitle_quality_check
    )
    if args.pipeline_transcribe_subtitle_min_chars is not None:
        spec.transcribe_subtitle_min_chars = int(args.pipeline_transcribe_subtitle_min_chars)
    if args.pipeline_transcribe_subtitle_min_words is not None:
        spec.transcribe_subtitle_min_words = int(args.pipeline_transcribe_subtitle_min_words)
    if args.pipeline_transcribe_subtitle_min_alnum_ratio is not None:
        spec.transcribe_subtitle_min_alnum_ratio = float(
            args.pipeline_transcribe_subtitle_min_alnum_ratio
        )
    if args.pipeline_transcribe_subtitle_max_repeat_line_ratio is not None:
        spec.transcribe_subtitle_max_repeat_line_ratio = float(
            args.pipeline_transcribe_subtitle_max_repeat_line_ratio
        )
    spec.transcribe_subtitle_audit = bool(args.pipeline_transcribe_subtitle_audit)
    if args.pipeline_transcribe_subtitle_audit_threshold is not None:
        spec.transcribe_subtitle_audit_threshold = float(
            args.pipeline_transcribe_subtitle_audit_threshold
        )
    if args.pipeline_transcribe_subtitle_audit_output:
        spec.transcribe_subtitle_audit_output = Path(
            args.pipeline_transcribe_subtitle_audit_output
        ).expanduser()
    spec.transcribe_subtitle_audit_fallback = bool(
        args.pipeline_transcribe_subtitle_audit_fallback
    )
    if args.pipeline_transcribe_subtitle_missing_path:
        spec.transcribe_subtitle_missing_path = Path(
            args.pipeline_transcribe_subtitle_missing_path
        ).expanduser()
    spec.transcribe_auto_language = args.pipeline_transcribe_auto_language
    spec.transcribe_language_map = args.pipeline_transcribe_language_map
    spec.transcribe_language_detect_model = args.pipeline_transcribe_detect_model
    spec.transcribe_language_detect_seconds = args.pipeline_transcribe_detect_seconds
    language_order = _split_csv(args.pipeline_transcribe_language_order)
    if language_order:
        spec.transcribe_language_order = language_order
    spec.transcribe_device = args.pipeline_transcribe_device
    spec.transcribe_max_chars = args.pipeline_transcribe_max_chars
    spec.transcribe_faster_whisper_batch_size = args.pipeline_transcribe_faster_whisper_batch_size
    spec.transcribe_faster_whisper_beam_size = args.pipeline_transcribe_faster_whisper_beam_size
    spec.transcribe_faster_whisper_compute_type = (
        args.pipeline_transcribe_faster_whisper_compute_type or ""
    )
    spec.transcribe_faster_whisper_cpu_threads = args.pipeline_transcribe_faster_whisper_cpu_threads
    spec.transcribe_faster_whisper_vad_filter = args.pipeline_transcribe_faster_whisper_vad_filter
    spec.transcribe_auto_tune = bool(args.pipeline_transcribe_auto_tune)
    spec.transcribe_ocr_pdf = args.pipeline_transcribe_ocr_pdf
    spec.transcribe_ocr_engine = args.pipeline_transcribe_ocr_engine
    spec.transcribe_ocr_lang = args.pipeline_transcribe_ocr_lang
    spec.transcribe_ocr_tessdata = args.pipeline_transcribe_ocr_tessdata
    if args.pipeline_transcribe_ocr_policy:
        spec.transcribe_ocr_policy = args.pipeline_transcribe_ocr_policy
    spec.transcribe_pdf_images = args.pipeline_transcribe_pdf_images
    if args.pipeline_transcribe_pdf_images_dir:
        spec.transcribe_pdf_images_dir = Path(args.pipeline_transcribe_pdf_images_dir).expanduser()
    if args.pipeline_fast_transcribe is not None:
        spec.fast_transcribe_enabled = bool(args.pipeline_fast_transcribe)
    spec.fast_transcribe_model_id = args.pipeline_fast_transcribe_model_id
    spec.fast_transcribe_compute_type = args.pipeline_fast_transcribe_compute_type
    spec.fast_transcribe_beam_size = args.pipeline_fast_transcribe_beam_size
    spec.fast_transcribe_temperature = args.pipeline_fast_transcribe_temperature
    spec.fast_transcribe_chunk_length = args.pipeline_fast_transcribe_chunk_length
    spec.fast_transcribe_batch_size = args.pipeline_fast_transcribe_batch_size
    spec.fast_transcribe_deny_keywords = [
        item.strip().lower()
        for item in (args.pipeline_fast_transcribe_deny_keywords or "").split(",")
        if item.strip()
    ]
    if args.pipeline_fast_transcribe_preextract is not None:
        spec.fast_transcribe_preextract = bool(args.pipeline_fast_transcribe_preextract)
    spec.fast_transcribe_preextract_workers = args.pipeline_fast_transcribe_preextract_workers
    spec.fast_transcribe_preextract_hwaccel = args.pipeline_fast_transcribe_preextract_hwaccel
    spec.fast_transcribe_preextract_keep = args.pipeline_fast_transcribe_preextract_keep
    spec.fast_transcribe_preextract_allow_fallback = (
        args.pipeline_fast_transcribe_preextract_allow_fallback
    )
    if args.pipeline_fast_transcribe_preextract_dir:
        spec.fast_transcribe_preextract_dir = Path(
            args.pipeline_fast_transcribe_preextract_dir
        ).expanduser()
    spec.chunk_engine = args.pipeline_chunk_engine
    if args.pipeline_chunk_engine_bin:
        spec.chunk_engine_bin = Path(args.pipeline_chunk_engine_bin).expanduser()
    if args.pipeline_chunk_tokenizer_json:
        spec.chunk_tokenizer_json = Path(args.pipeline_chunk_tokenizer_json).expanduser()
    if args.pipeline_code_max_lines is not None:
        spec.code_max_lines = args.pipeline_code_max_lines
    if args.pipeline_code_overlap_lines is not None:
        spec.code_overlap_lines = args.pipeline_code_overlap_lines
    spec.dedup_engine = args.pipeline_dedup_engine
    if args.pipeline_dedup_engine_bin:
        spec.dedup_engine_bin = Path(args.pipeline_dedup_engine_bin).expanduser()
    spec.parquet_mirror = args.pipeline_parquet_mirror
    if args.pipeline_parquet_dir:
        spec.parquet_mirror_dir = Path(args.pipeline_parquet_dir).expanduser()
    spec.performance_preset = args.pipeline_performance_preset
    if args.pipeline_performance_large_threshold is not None:
        spec.performance_large_run_threshold = max(0, int(args.pipeline_performance_large_threshold))
    spec.auto_denylist = bool(args.pipeline_auto_deny)
    if args.pipeline_auto_deny_path:
        spec.auto_denylist_path = Path(args.pipeline_auto_deny_path).expanduser()
    spec.ffprobe_binary = args.pipeline_ffprobe
    if args.pipeline_progressive is not None:
        spec.progressive_enabled = bool(args.pipeline_progressive)
    spec.locks_enabled = not args.pipeline_no_locks
    if args.pipeline_lock_wait is not None:
        spec.lock_wait_seconds = None if args.pipeline_lock_wait < 0 else args.pipeline_lock_wait
    if args.pipeline_lock_stale is not None:
        spec.lock_stale_seconds = args.pipeline_lock_stale
    if spec.transcribe_enabled and not args.allow_cpu:
        if spec.transcribe_device == "cpu":
            raise RuntimeError(
                "Transcribe device is set to cpu. Use --allow-cpu or switch to --pipeline-transcribe-device cuda."
            )
        if spec.transcribe_device == "auto":
            spec.transcribe_device = "cuda"
    if spec.transcribe_enabled and spec.transcribe_device == "cuda" and not _gpu_available(
        use_torch=False
    ):
        if not args.allow_cpu:
            raise RuntimeError("GPU not available for transcribe. Use --allow-cpu to continue.")
        if language == "de":
            print(
                "WARNUNG: Transcribe-Device ist auf cuda gesetzt, aber keine GPU erkannt. "
                "Der Lauf kann fehlschlagen oder auf CPU zurueckfallen."
            )
        else:
            print(
                "WARNING: Transcribe device is set to cuda, but no GPU was detected. "
                "The run may fail or fall back to CPU."
            )
    spec.teach_llm_enabled = args.pipeline_teach_llm
    if spec.teach_llm_enabled:
        spec.teach_llm_provider = args.pipeline_teach_llm_provider or config.llm.provider
        spec.teach_llm_model_path = (
            args.pipeline_teach_llm_model_path or config.llm.model_path
        )
        spec.teach_llm_model_id = (
            args.pipeline_teach_llm_model_id or config.llm.model_id
        )
        spec.teach_llm_llama_binary = config.llm.llama_cpp_binary
        spec.teach_llm_context_length = config.llm.context_length
        spec.teach_llm_gpu_layers = config.llm.gpu_layers
        spec.teach_llm_threads = config.llm.threads
        spec.teach_llm_device = config.llm.device
        spec.teach_llm_max_new_tokens = (
            args.pipeline_teach_llm_max_tokens or config.llm.max_new_tokens
        )
        if args.pipeline_teach_llm_max_output_chars is not None:
            spec.teach_llm_max_output_chars = args.pipeline_teach_llm_max_output_chars
        if args.pipeline_teach_llm_require_quote is not None:
            spec.teach_llm_require_quote = bool(args.pipeline_teach_llm_require_quote)
        if args.pipeline_teach_llm_quote_min_words is not None:
            spec.teach_llm_quote_min_words = max(1, int(args.pipeline_teach_llm_quote_min_words))
        if args.pipeline_teach_llm_max_retries is not None:
            spec.teach_llm_max_retries = max(0, int(args.pipeline_teach_llm_max_retries))
        spec.teach_llm_temperature = (
            args.pipeline_teach_llm_temperature
            if args.pipeline_teach_llm_temperature is not None
            else config.llm.temperature
        )
        spec.teach_llm_thinking_mode = args.pipeline_teach_llm_thinking_mode
        spec.teach_llm_quantization = (
            args.pipeline_teach_llm_quantization
            if args.pipeline_teach_llm_quantization is not None
            else config.llm.quantization
        )
        spec.teach_llm_max_gpu_memory_gb = args.pipeline_teach_llm_max_gpu_memory
        spec.teach_llm_languages = [
            lang.strip().lower()
            for lang in args.pipeline_teach_llm_languages.split(",")
            if lang.strip()
        ]
        if args.pipeline_teach_llm_max_units:
            spec.teach_llm_max_units = args.pipeline_teach_llm_max_units
        spec.teach_llm_boost_mode = args.pipeline_teach_llm_boost_mode
        spec.teach_llm_boost_use_llm = args.pipeline_teach_llm_boost_use_llm
        spec.teach_llm_boost_language = args.pipeline_teach_llm_boost_language
        if not args.allow_cpu and spec.teach_llm_provider == "transformers":
            device = (spec.teach_llm_device or "auto").strip().lower()
            if device == "cpu":
                raise RuntimeError(
                    "Teach-LLM device is set to cpu. Use --allow-cpu or switch to a CUDA device."
                )
            if device == "auto":
                spec.teach_llm_device = "cuda"
        if spec.teach_llm_provider == "transformers" and spec.teach_llm_device == "cuda":
            if not _gpu_available(use_torch=True):
                if not args.allow_cpu:
                    raise RuntimeError("GPU not available for teach-llm. Use --allow-cpu to continue.")
                if language == "de":
                    print(
                        "WARNUNG: Teach-LLM ist auf cuda gesetzt, aber keine GPU erkannt. "
                        "Der Lauf kann fehlschlagen oder auf CPU zurueckfallen."
                    )
                else:
                    print(
                        "WARNING: Teach-LLM is set to cuda, but no GPU was detected. "
                        "The run may fail or fall back to CPU."
                    )

    if args.pipeline_teach_quality is not None:
        spec.teach_quality_enabled = args.pipeline_teach_quality
    spec.teach_quality_min_instruction_chars = args.pipeline_teach_quality_min_instruction_chars
    spec.teach_quality_min_input_chars = args.pipeline_teach_quality_min_input_chars
    spec.teach_quality_min_output_chars = args.pipeline_teach_quality_min_output_chars
    spec.teach_quality_max_output_chars = args.pipeline_teach_quality_max_output_chars
    spec.teach_quality_min_bullets = args.pipeline_teach_quality_min_bullets
    spec.teach_quality_max_bullets = args.pipeline_teach_quality_max_bullets
    spec.teach_quality_min_overlap = args.pipeline_teach_quality_min_overlap
    spec.teach_quality_max_output_ratio = args.pipeline_teach_quality_max_output_ratio
    spec.teach_quality_allow_fallback = bool(args.pipeline_teach_quality_allow_fallback)
    spec.teach_quality_preset = args.pipeline_teach_quality_preset
    _apply_teach_quality_preset(spec, args.pipeline_teach_quality_preset)

    if args.pipeline_curriculum is not None:
        spec.curriculum_enabled = args.pipeline_curriculum

    if args.pipeline_no_rkc:
        spec.rkc_enabled = False
    elif args.pipeline_rkc:
        spec.rkc_enabled = True
    else:
        spec.rkc_enabled = config.rkc.enabled
    spec.rkc_version = config.rkc.version
    spec.rkc_require_human_review = config.rkc.require_human_review
    spec.rkc_capture_decisions = config.rkc.capture_decisions
    spec.rkc_min_quality = config.rkc.min_quality
    spec.rkc_min_engineering_value = config.rkc.min_engineering_value
    spec.rkc_min_curriculum_level = config.rkc.min_curriculum_level
    spec.rkc_max_curriculum_level = config.rkc.max_curriculum_level

    if args.pipeline_train_stub and args.pipeline_train_real:
        raise RuntimeError("Use either --pipeline-train-stub or --pipeline-train-real.")
    if args.pipeline_train_script:
        spec.training_script = Path(args.pipeline_train_script)
    elif args.pipeline_train_stub:
        spec.training_engine = "stub"
    elif args.pipeline_train_real:
        spec.training_engine = "unsloth"
    spec.training_model_id = args.pipeline_train_model_id
    spec.training_dataset = args.pipeline_train_dataset
    if args.pipeline_train_output_dir:
        spec.training_output_dir = Path(args.pipeline_train_output_dir)
    spec.training_allow_download = bool(args.pipeline_train_allow_download)
    if args.pipeline_train_arg:
        spec.training_extra_args = list(args.pipeline_train_arg)
    explicit_train_engine = bool(
        getattr(args, "_pipeline_train_engine_explicit", False)
    )
    if (
        args.pipeline_train_engine
        and not args.pipeline_train_stub
        and not args.pipeline_train_real
        and (explicit_train_engine or not spec.lite_mode)
    ):
        spec.training_engine = args.pipeline_train_engine
    elif spec.lite_mode and not args.pipeline_train_real and not args.pipeline_train_script:
        spec.training_engine = "stub"
    if spec.training_engine:
        engine = resolve_engine(spec.training_engine)
        if engine.requires_gpu and not _gpu_available(use_torch=True):
            if not args.allow_cpu:
                raise RuntimeError(
                    f"GPU not available for training engine '{engine.name}'. Use --allow-cpu or --pipeline-train-stub."
                )
            if language == "de":
                print(
                    f"WARNUNG: Training-Engine '{engine.name}' benoetigt eine GPU, "
                    "aber keine GPU wurde erkannt. Der Lauf kann fehlschlagen oder sehr langsam sein."
                )
            else:
                print(
                    f"WARNING: Training engine '{engine.name}' requires GPU, "
                    "but no GPU was detected. The run may fail or be very slow."
                )

    if benchmark_overrides:
        applied = _apply_pipeline_overrides(spec, benchmark_overrides)
        if applied:
            spec.benchmark_overrides = applied
    if recovery_overrides:
        applied = _apply_pipeline_overrides(spec, recovery_overrides)
        if applied:
            spec.recovery_overrides = applied
        else:
            spec.recovery_overrides = dict(recovery_overrides)

    pipeline = DataCurationPipeline(spec)
    if auto_resume:
        pipeline.stats["resume_auto"] = True
    steps = pipeline._resolve_steps()
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    pipeline.downloads_dir.mkdir(parents=True, exist_ok=True)
    if not pipeline.manifest_path.exists():
        pipeline._write_manifest(state="pending", steps_requested=steps)
    callbacks = [log_router.handle_pipeline_event, _resume_progress_callback(pipeline.run_id)]
    if interface_manager:
        callbacks.insert(0, interface_manager.publish_event)
    spec.event_callback = compose_event_callbacks(*callbacks)
    resume_args = [
        "--mode",
        "llm-pipeline",
        "--pipeline-run-id",
        pipeline.run_id,
        "--pipeline-resume",
    ]
    if args.pipeline_workspace_root:
        resume_args.extend(["--pipeline-workspace-root", args.pipeline_workspace_root])
    if args.pipeline_curator_root:
        resume_args.extend(["--pipeline-curator-root", args.pipeline_curator_root])
    if args.pipeline_full:
        resume_args.append("--pipeline-full")
    elif args.pipeline_lite:
        resume_args.append("--pipeline-lite")
    if args.allow_cpu:
        resume_args.append("--allow-cpu")

    set_resume_entry(
        {
            "mode": "llm-pipeline",
            "pending": True,
            "status": "running",
            "run_id": pipeline.run_id,
            "workspace": str(pipeline.workspace),
            "label": spec.task,
            "args": resume_args,
            "auto_resume": auto_resume,
            "spec": _serialize_pipeline_spec(spec),
        }
    )
    monitor = None
    if args.live_status and sys.stdout.isatty():
        interval = args.live_status_interval
        if interval is None:
            interval = _benchmark_live_interval(
                lambda: (
                    _read_jsonl_file(pipeline.events_path),
                    _read_json_file(pipeline.manifest_path),
                ),
                samples=args.live_status_samples,
            )
        monitor = LiveStatusMonitor(
            pipeline_events=pipeline.events_path,
            pipeline_manifest=pipeline.manifest_path,
            workflow_events=None,
            interval=interval,
            samples=args.live_status_samples,
        )
        monitor.start()
    try:
        result = pipeline.run()
    except KeyboardInterrupt:
        update_resume_status(pending=True, status="interrupted")
        raise
    except Exception:
        update_resume_status(pending=True, status="failed")
        raise
    else:
        update_resume_status(pending=False, status="completed")
    finally:
        if monitor:
            monitor.stop()
    if args.pipeline_print_summary:
        summary_path = Path(result["workspace"]) / "pipeline_summary.json"
        if summary_path.exists():
            payload = json.loads(summary_path.read_text(encoding="utf-8"))
            print(json.dumps(payload, ensure_ascii=False, indent=2))


def _run_assistant_builder(args: argparse.Namespace) -> None:
    if not args.assistant_spec:
        raise RuntimeError("--assistant-spec is required for assistant-builder mode.")
    script = ROOT / "scripts" / "assistant_builder.py"
    if not script.exists():
        raise FileNotFoundError(f"Missing assistant builder script: {script}")
    cmd = [sys.executable, str(script), "--spec", args.assistant_spec]
    if args.assistant_dry_run:
        cmd.append("--dry-run")
    if args.assistant_print_summary:
        cmd.append("--print-summary")
    subprocess.run(cmd, check=True)


def _run_memory_stats(config: ChappieConfig) -> None:
    from memory.memory_manager import MemoryManager

    memory = MemoryManager.from_config(config)
    print(json.dumps(memory.stats(), indent=2))


def _run_memory_query(args: argparse.Namespace) -> None:
    from memory.persistence import load_all

    def parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        raw = value.strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            return None
        if parsed.tzinfo:
            return parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed

    after_dt = parse_iso_datetime(args.memory_after)
    before_dt = parse_iso_datetime(args.memory_before)
    if args.memory_after and after_dt is None:
        raise ValueError("Invalid --memory-after timestamp. Use ISO 8601.")
    if args.memory_before and before_dt is None:
        raise ValueError("Invalid --memory-before timestamp. Use ISO 8601.")

    levels = ["stm", "mtm", "ltm"]
    if args.memory_level and args.memory_level != "all":
        levels = [args.memory_level]

    records = []
    for level in levels:
        records.extend(load_all(level))

    tag_filter = set(t.strip() for t in (args.memory_tag or []) if t.strip())
    text_filter = args.memory_text.lower() if args.memory_text else None
    id_filter = args.memory_id or None
    source_filter = args.memory_source or None

    filtered = []
    for record in records:
        record_dt = parse_iso_datetime(record.created_at)
        if id_filter and id_filter not in record.id:
            continue
        if source_filter and record.source != source_filter:
            continue
        if tag_filter and not tag_filter.issubset(set(record.tags or [])):
            continue
        if text_filter:
            if text_filter not in str(record.content).lower():
                continue
        if after_dt:
            if record_dt is None or record_dt < after_dt:
                continue
        if before_dt:
            if record_dt is None or record_dt > before_dt:
                continue
        filtered.append((record, record_dt))

    def sort_key(item: tuple) -> object:
        record, record_dt = item
        if args.memory_sort == "importance":
            return record.importance
        if args.memory_sort == "id":
            return record.id
        return record_dt or datetime.min

    reverse = args.memory_order == "desc"
    filtered.sort(key=sort_key, reverse=reverse)
    if args.memory_limit and args.memory_limit > 0:
        filtered = filtered[: args.memory_limit]

    payload = []
    for record, _ in filtered:
        item = record.to_dict()
        if not args.memory_show_content:
            item.pop("content", None)
            item.pop("metadata", None)
            item.pop("context", None)
        payload.append(item)

    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _read_boost_prompt(raw: Optional[str]) -> str:
    if not raw:
        raise ValueError("Missing --boost-prompt")
    value = str(raw).strip()
    if value.startswith("@"):
        path = Path(value[1:]).expanduser()
        if not path.exists():
            raise FileNotFoundError(path)
        return path.read_text(encoding="utf-8").strip()
    return value


def _run_boost_mode(args: argparse.Namespace, config: ChappieConfig) -> None:
    settings = load_settings(SETTINGS_PATH)
    prompt = _read_boost_prompt(args.boost_prompt)
    language = args.boost_language or settings.get("language", "de")

    boost_max_gpu_memory = (
        args.boost_max_gpu_memory
        if args.boost_max_gpu_memory is not None
        else settings.get("boost_max_gpu_memory_gb")
    )
    boost_answer_max_tokens = (
        args.boost_answer_max_tokens
        if args.boost_answer_max_tokens is not None
        else settings.get("boost_answer_max_tokens")
    )
    boost_answer_max_chars = (
        args.boost_answer_max_chars
        if args.boost_answer_max_chars is not None
        else settings.get("boost_answer_max_chars")
    )
    boost_answer_thinking_mode = (
        args.boost_answer_thinking_mode
        or settings.get("boost_answer_thinking_mode")
        or "fast"
    )
    boost_strategy = str(settings.get("boost_llm_strategy", "auto") or "auto").lower()
    fallback_id = str(settings.get("boost_llm_model_id", "") or "").strip()
    fallback_provider = str(settings.get("boost_llm_provider", "transformers") or "transformers").lower()
    fallback_quant = str(settings.get("boost_llm_quantization", config.llm.quantization))
    fallback_max_gpu = settings.get("boost_llm_max_gpu_memory_gb")

    primary_config = config
    if boost_max_gpu_memory is not None and config.llm.provider == "transformers":
        primary_config = config.model_copy(
            update={
                "llm": config.llm.model_copy(
                    update={"max_gpu_memory_gb": float(boost_max_gpu_memory)}
                )
            }
        )

    fallback_config = None
    if fallback_id and fallback_provider in {"transformers", "llama_cpp"}:
        fallback_llm = config.llm.model_copy(
            update={
                "provider": fallback_provider,
                "model_id": fallback_id,
                "quantization": fallback_quant,
                "max_gpu_memory_gb": fallback_max_gpu,
            }
        )
        fallback_config = config.model_copy(update={"llm": fallback_llm})

    llm = None
    llm_source = None
    if primary_config.llm.provider != "none":
        try:
            if boost_strategy == "fallback" and fallback_config:
                llm = build_llm(fallback_config)
                llm_source = "fallback"
            else:
                llm = build_llm(primary_config)
                llm_source = "primary"
        except Exception:
            if boost_strategy == "auto" and fallback_config:
                llm = build_llm(fallback_config)
                llm_source = "fallback"
            else:
                raise

    memory_manager = None
    if settings.get("booster_enable_memory", True):
        memory_manager = MemoryManager.from_config(
            config,
            load_persisted=config.memory_policy.load_persisted_on_start,
        )

    result = run_booster(
        prompt,
        llm=llm,
        settings=settings,
        source_root=ROOT,
        memory_manager=memory_manager,
        language=str(language),
    )

    boosted_prompt = (result.get("boosted") or {}).get("boosted_prompt") or prompt
    if boost_answer_max_chars and len(str(boosted_prompt)) > int(boost_answer_max_chars):
        boosted_prompt = str(boosted_prompt)[: int(boost_answer_max_chars)].rstrip()
    if args.boost_answer:
        if llm is None:
            raise ValueError("boost answer requires llm.provider to be configured.")
        answer_prompt = str(boosted_prompt)
        context_items = result.get("context") or []
        if context_items:
            normalized = normalize_language(str(language))
            if normalized == "de":
                answer_prompt = (
                    "Nutze den Kontext unten fuer die Antwort. "
                    "Wenn der Kontext nicht reicht, sage das klar, fasse das Vorhandene zusammen "
                    "und frage nach Details.\n\n"
                    f"Kontext:\n{_format_context(context_items, max_chars=6000)}\n\n"
                    f"Frage:\n{boosted_prompt}\n"
                )
            else:
                answer_prompt = (
                    "Use the context below to answer. If context is insufficient, say so, "
                    "summarize what is available, and ask for details.\n\n"
                    f"Context:\n{_format_context(context_items, max_chars=6000)}\n\n"
                    f"Question:\n{boosted_prompt}\n"
                )
            result["answer_prompt"] = answer_prompt
        use_tools = bool(args.boost_use_tools)
        tool_router = None
        if use_tools:
            tool_router = build_default_tool_router(
                source_root=ROOT,
                memory_manager=memory_manager,
                pipeline_root=Path("storage") / "pipelines",
                artifacts_root=Path("storage") / "artifacts",
            )
        runner = LLMToolRunner(llm, tool_router)
        try:
            answer = runner.run(
                answer_prompt,
                use_tools=use_tools,
                thinking_mode=str(boost_answer_thinking_mode),
                max_thinking_tokens=boost_answer_max_tokens,
                temperature=float(primary_config.llm.temperature),
            )
        except RuntimeError as exc:
            if "CUDA out of memory" in str(exc) and fallback_config and llm_source != "fallback":
                llm = build_llm(fallback_config)
                llm_source = "fallback"
                runner = LLMToolRunner(llm, tool_router)
                answer = runner.run(
                    answer_prompt,
                    use_tools=use_tools,
                    thinking_mode=str(boost_answer_thinking_mode),
                    max_thinking_tokens=boost_answer_max_tokens,
                    temperature=float(primary_config.llm.temperature),
                )
            else:
                if "CUDA out of memory" in str(exc):
                    print(
                        "[Boost] GPU OOM. Try --boost-answer-max-tokens / --boost-answer-max-chars "
                        "or use a smaller model / llama.cpp.",
                        file=sys.stderr,
                    )
                raise
        result["answer"] = answer
        result["answer_used_tools"] = use_tools
        if llm_source:
            result["answer_llm_source"] = llm_source
            result["answer_llm_model_id"] = (
                fallback_id if llm_source == "fallback" and fallback_id else primary_config.llm.model_id
            )
        if args.boost_answer_output:
            answer_path = Path(args.boost_answer_output)
            answer_path.parent.mkdir(parents=True, exist_ok=True)
            answer_path.write_text(str(answer), encoding="utf-8")

    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.boost_output:
        output_path = Path(args.boost_output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(payload, encoding="utf-8")
    print(payload)


def _load_workflow_yaml(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(path)
    try:
        import yaml  # type: ignore
    except Exception as exc:
        raise RuntimeError("PyYAML is required for workflow YAML files.") from exc

    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Workflow YAML must be a mapping: {path}")
    payload["_path"] = str(path)
    return payload


SUPPORTED_WORKFLOW_ACTIONS = {
    "analyze.structure",
    "analyze.modules",
    "analyze.architecture",
    "analyze.subsystem",
    "verify.constraints",
    "document.generate",
    "llm.generate",
    "compare.files",
}

WORKFLOW_CONSTRAINT_KEYS = {
    "allow_suggestions",
    "allow_code_changes",
    "allow_goal_inference",
    "require_traceability",
    "forbid_optimization_language",
    "forbid_future_projection",
}

WORKFLOW_ACTIONS_REQUIRING_OUTPUT = {
    "analyze.structure",
    "analyze.modules",
    "analyze.architecture",
    "analyze.subsystem",
    "verify.constraints",
    "llm.generate",
    "compare.files",
}


def _validate_workflow(workflow: Dict[str, Any]) -> None:
    errors: List[str] = []
    workflow_id = workflow.get("id")
    if not workflow_id:
        errors.append("Missing workflow id.")

    source_path = workflow.get("inputs", {}).get("source", {}).get("path")
    if not source_path:
        errors.append("Missing inputs.source.path.")

    constraints = workflow.get("constraints") or {}
    if not isinstance(constraints, dict):
        errors.append("constraints must be a mapping.")
    else:
        for key, value in constraints.items():
            if key not in WORKFLOW_CONSTRAINT_KEYS:
                errors.append(f"Unknown constraint key: {key}")
                continue
            if not isinstance(value, bool):
                errors.append(f"Constraint {key} must be boolean.")

    steps = workflow.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("Workflow steps must be a non-empty list.")
    else:
        for step in steps:
            if not isinstance(step, dict):
                errors.append("Workflow step must be a mapping.")
                continue
            step_id = step.get("id")
            action = step.get("action")
            if not step_id:
                errors.append("Workflow step missing id.")
            if action not in SUPPORTED_WORKFLOW_ACTIONS:
                errors.append(f"Unsupported workflow action: {action}")
                continue
            if action in WORKFLOW_ACTIONS_REQUIRING_OUTPUT and not step.get("output"):
                errors.append(f"Action {action} requires output.")
            if action == "analyze.subsystem" and not step.get("target"):
                errors.append("analyze.subsystem requires target.")
            if action == "document.generate":
                sections = step.get("template", {}).get("sections")
                if not isinstance(sections, list) or not sections:
                    errors.append("document.generate requires template.sections list.")
            if action == "compare.files":
                if not step.get("a_path") or not step.get("b_path"):
                    errors.append("compare.files requires a_path and b_path.")
            if action == "llm.generate":
                instruction = step.get("instruction") or step.get("prompt")
                if not instruction and not step.get("instruction_from"):
                    errors.append("llm.generate requires instruction or instruction_from.")
                tools = step.get("tools")
                if tools is not None and not isinstance(tools, list):
                    errors.append("llm.generate tools must be a list.")
                memory_cfg = step.get("memory")
                if memory_cfg is not None and not isinstance(memory_cfg, dict):
                    errors.append("llm.generate memory must be a mapping.")

    if errors:
        raise ValueError("Workflow validation failed: " + " ".join(errors))


def _resolve_workflow_paths(args: argparse.Namespace) -> List[Path]:
    if args.workflow_path:
        return [Path(path) for path in args.workflow_path]

    root = Path(args.workflow_dir)
    if not root.exists():
        raise FileNotFoundError(root)
    return sorted([*root.glob("*.yaml"), *root.glob("*.yml")])


def _collect_module_map(source_root: Path) -> List[Dict[str, Any]]:
    skip = {
        ".git",
        ".venv",
        ".pytest_cache",
        "__pycache__",
        "node_modules",
        "storage",
        "artifacts",
        "chappie_core.egg-info",
    }
    module_dirs = []
    for entry in source_root.iterdir():
        if not entry.is_dir():
            continue
        if entry.name in skip:
            continue
        if any(entry.glob("*.py")) or (entry / "__init__.py").exists():
            module_dirs.append(entry)

    def list_files(module_dir: Path) -> List[str]:
        files = sorted(module_dir.glob("*.py"))
        return [str(path) for path in files]

    summaries = {
        "chappie_core": "Core configuration, constraints, lifecycle, profiles, logging, and orchestration.",
        "memory": "Layered memory system with STM, MTM, LTM and persistence helpers.",
        "reasoning": "Deterministic planning, decomposition, verification, A/B comparison, and RKC scoring.",
        "interfaces": "External boundaries for CLI, LLM, STT, and TTS adapters and factories.",
        "workflows": "Workflow framework plus RKC curation and data pipeline orchestration.",
        "artifacts": "Artifact models, persistence helpers, and version tracking utilities.",
        "scripts": "Entry points and operational tools for running modes and utilities.",
        "tests": "Pytest coverage for constraints, memory, reasoning, and workflows.",
    }

    module_map = []
    for module_dir in sorted(module_dirs, key=lambda p: p.name):
        module_map.append(
            {
                "name": module_dir.name,
                "files": list_files(module_dir),
                "summary": summaries.get(module_dir.name, "Project module."),
            }
        )
    return module_map


def _render_module_overview(module_map: List[Dict[str, Any]]) -> str:
    lines = ["# Module Overview", "", "Structured overview of modules and responsibilities.", ""]
    for module in module_map:
        lines.append(f"## {module['name']}")
        lines.append("Files:")
        for filename in module["files"]:
            lines.append(f"- {filename}")
        lines.append(f"Responsibility: {module['summary']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _render_module_doc(
    module: Dict[str, Any],
    sections: List[str],
    *,
    require_traceability: bool = False,
) -> str:
    lines = [f"# Module: {module['name']}", ""]
    for section in sections:
        lines.append(f"## {section}")
        if section.lower() == "purpose":
            lines.append(module["summary"])
        elif section.lower() == "public interfaces":
            lines.append("See module files for public entry points.")
        elif section.lower() == "internal dependencies":
            lines.append("Uses internal modules and standard library dependencies.")
        elif section.lower() == "data flow":
            lines.append("Data flows through functions and classes within the module.")
        elif section.lower() == "constraints applied":
            lines.append("No autonomous actions; behavior is user initiated.")
        else:
            lines.append("Information available in source files.")
        lines.append("")

    if require_traceability:
        lines.append("## Traceability")
        lines.append("Files:")
        for filename in module["files"]:
            lines.append(f"- {filename}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _render_system_documentation(context: Dict[str, Any]) -> str:
    architecture = context.get("architecture_model", {})
    memory_model = context.get("memory_model", {})
    reasoning_model = context.get("reasoning_model", {})
    constraints_summary = context.get("constraints_summary", {})

    lines = [
        "# Chappie System Documentation",
        "",
        "## Architecture",
        "Components:",
    ]
    for item in architecture.get("components", []):
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## Data Flow",
            "Input -> constraints -> workflows or reasoning -> memory -> artifacts",
            "",
            "## Memory Model",
            memory_model.get("summary", "Layered STM, MTM, and LTM memory with persistence."),
            "",
            "## Reasoning Model",
            reasoning_model.get("summary", "Planner, decomposer, verifier, and comparison tools."),
            "",
            "## Constraints Summary",
        ]
    )
    for item in constraints_summary.get("immutable_constraints", []):
        lines.append(f"- {item}")
    return "\n".join(lines).rstrip() + "\n"


def _select_module_map(module_map: List[Dict[str, Any]], target: Optional[str]) -> List[Dict[str, Any]]:
    if not target:
        return module_map
    normalized = target.strip().strip("/").split("/")[0]
    if not normalized or normalized in {".", "./"}:
        return module_map
    return [module for module in module_map if module["name"] == normalized]


def _build_constraints_summary() -> Dict[str, Any]:
    from chappie_core import constraints as constraint_module

    return {
        "immutable_constraints": sorted(constraint_module.IMMUTABLE_CONSTRAINTS.keys()),
        "allowed_capabilities": sorted(constraint_module.ALLOWED_CAPABILITIES),
        "forbidden_capabilities": sorted(constraint_module.FORBIDDEN_CAPABILITIES),
    }


def _safe_read_text(
    path: str,
    *,
    source_root: Path,
    max_chars: int = 8000,
) -> Dict[str, Any]:
    raw_path = (path or "").strip()
    if not raw_path:
        return {"error": "missing_path"}
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = source_root / candidate
    try:
        resolved = candidate.resolve()
    except Exception:
        return {"error": f"invalid_path: {raw_path}"}
    try:
        source_root_resolved = source_root.resolve()
    except Exception:
        source_root_resolved = source_root
    if resolved != source_root_resolved and source_root_resolved not in resolved.parents:
        return {"error": f"path_outside_source_root: {raw_path}"}
    if not resolved.exists() or not resolved.is_file():
        return {"error": f"file_not_found: {raw_path}"}
    text = resolved.read_text(encoding="utf-8", errors="ignore")
    truncated = False
    if max_chars > 0 and len(text) > max_chars:
        text = text[:max_chars]
        truncated = True
    return {
        "path": str(resolved),
        "chars": len(text),
        "truncated": truncated,
        "text": text,
    }


def _compare_files_payload(
    *,
    source_root: Path,
    a_path: str,
    b_path: str,
    max_chars: int = 8000,
) -> Dict[str, Any]:
    import difflib

    a_info = _safe_read_text(a_path, source_root=source_root, max_chars=max_chars)
    b_info = _safe_read_text(b_path, source_root=source_root, max_chars=max_chars)
    ratio = None
    if "text" in a_info and "text" in b_info:
        ratio = difflib.SequenceMatcher(None, a_info["text"], b_info["text"]).ratio()
    notes = []
    if a_info.get("truncated") or b_info.get("truncated"):
        notes.append("Texts truncated for comparison.")
    return {
        "a": a_info,
        "b": b_info,
        "similarity_ratio": ratio,
        "notes": notes,
    }


def _workflow_versions_path() -> Path:
    return Path("storage") / "artifacts" / "workflow_versions.json"


def _make_workflow_run_id(workflow_id: str) -> str:
    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    return f"{workflow_id}_{stamp}_{uuid.uuid4().hex[:6]}"


def _format_workflow_human_line(event: Dict[str, Any]) -> Optional[str]:
    label = str(event.get("event") or "")
    if not label:
        return None
    stamp = event.get("timestamp") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    workflow_id = event.get("workflow_id") or "-"
    run_id = event.get("run_id") or "-"
    if label == "workflow_start":
        steps_total = event.get("steps_total") or "-"
        return f"{stamp} WORKFLOW START id={workflow_id} run_id={run_id} steps={steps_total}"
    if label == "workflow_complete":
        artifacts = event.get("artifacts") or []
        return f"{stamp} WORKFLOW COMPLETE id={workflow_id} run_id={run_id} artifacts={len(artifacts)}"
    if label == "workflow_error":
        error = event.get("error") or "-"
        return f"{stamp} WORKFLOW ERROR id={workflow_id} run_id={run_id} error={error}"
    if label == "step_start":
        step_id = event.get("step_id") or "-"
        idx = event.get("step_index") or "-"
        action = event.get("action") or "-"
        return f"{stamp} WORKFLOW STEP START id={workflow_id} run_id={run_id} step={step_id} idx={idx} action={action}"
    if label == "step_end":
        step_id = event.get("step_id") or "-"
        idx = event.get("step_index") or "-"
        action = event.get("action") or "-"
        return f"{stamp} WORKFLOW STEP END id={workflow_id} run_id={run_id} step={step_id} idx={idx} action={action}"
    return None


def _append_workflow_human_log(path: Path, event: Dict[str, Any]) -> None:
    line = _format_workflow_human_line(event)
    if not line:
        return
    human_log = path.parent / "human_log.txt"
    human_log.parent.mkdir(parents=True, exist_ok=True)
    with human_log.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def _append_workflow_event(path: Path, payload: Dict[str, Any]) -> None:
    event = dict(payload)
    event.setdefault("timestamp", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=True) + "\n")
    _append_workflow_human_log(path, event)


def _load_workflow_versions(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"entries": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"entries": []}
    if isinstance(payload, dict) and isinstance(payload.get("entries"), list):
        return payload
    return {"entries": []}


def _next_workflow_version(entries: List[Dict[str, Any]], key: str) -> Tuple[int, Optional[str]]:
    matching = [entry for entry in entries if entry.get("key") == key]
    if not matching:
        return 1, None
    latest = max(matching, key=lambda entry: entry.get("version", 0))
    return int(latest.get("version", 0)) + 1, latest.get("artifact_id")


def _register_workflow_artifact(
    *,
    workflow_id: str,
    workflow_path: Optional[str],
    artifact_type: str,
    artifact_name: str,
    output_path: Path,
    fmt: str,
    constraints: Dict[str, Any],
) -> Path:
    from artifacts.artifact import Artifact
    from artifacts.persistence import save_artifact

    versions_path = _workflow_versions_path()
    versions_path.parent.mkdir(parents=True, exist_ok=True)
    versions_payload = _load_workflow_versions(versions_path)
    entries = versions_payload["entries"]

    key = f"{workflow_id}:{artifact_type}:{artifact_name}:{output_path.name}"
    version, parent_artifact_id = _next_workflow_version(entries, key)

    artifact = Artifact(
        artifact_type=artifact_type,
        content={
            "workflow_id": workflow_id,
            "artifact_name": artifact_name,
            "format": fmt,
            "output_path": str(output_path),
        },
        source=workflow_id,
        metadata={
            "workflow_path": workflow_path,
            "artifact_name": artifact_name,
            "version": version,
            "parent_artifact_id": parent_artifact_id,
            "output_path": str(output_path),
            "format": fmt,
            "constraints": constraints,
        },
    )

    artifact_path = save_artifact(artifact)
    entries.append(
        {
            "key": key,
            "workflow_id": workflow_id,
            "artifact_type": artifact_type,
            "artifact_name": artifact_name,
            "version": version,
            "parent_artifact_id": parent_artifact_id,
            "artifact_id": artifact.id,
            "artifact_path": str(artifact_path),
            "output_path": str(output_path),
            "created_at": artifact.created_at,
        }
    )
    versions_path.write_text(json.dumps(versions_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact_path


def _run_workflow(
    workflow: Dict[str, Any],
    *,
    source_root: Path,
    output_root: Optional[Path],
    config: ChappieConfig,
    workflow_defaults: Optional[Dict[str, Any]] = None,
    status_writer: Optional[Callable[[Dict[str, Any]], None]] = None,
    workflow_run_id: Optional[str] = None,
) -> List[Path]:
    _validate_workflow(workflow)
    workflow_id = workflow.get("id", "workflow")
    capabilities = workflow.get("capabilities_required") or []
    constraints = workflow.get("constraints") or {}
    require_traceability = bool(constraints.get("require_traceability"))
    steps = workflow.get("steps", []) or []

    if status_writer:
        status_writer(
            {
                "event": "workflow_start",
                "workflow_id": workflow_id,
                "run_id": workflow_run_id,
                "steps_total": len(steps),
            }
        )

    kernel = ConstraintKernel()
    for capability in capabilities:
        kernel.validate_capability(str(capability))

    settings = load_settings(SETTINGS_PATH)
    defaults = workflow_defaults or get_workflow_defaults(settings)
    auto_boost_default = bool(defaults.get("auto_boost", settings.get("auto_boost", False)))
    use_tools_default = bool(defaults.get("use_tools", False))
    thinking_mode_default = str(defaults.get("thinking_mode", "adaptive") or "adaptive").lower()
    if thinking_mode_default not in {"fast", "adaptive", "deep"}:
        thinking_mode_default = "adaptive"
    max_thinking_tokens_default = defaults.get("max_thinking_tokens")
    if not isinstance(max_thinking_tokens_default, int):
        max_thinking_tokens_default = None
    temperature_default = defaults.get("temperature")
    if temperature_default is not None:
        try:
            temperature_default = float(temperature_default)
        except (TypeError, ValueError):
            temperature_default = None
    booster_language = str(settings.get("language") or "de")

    module_map = _collect_module_map(source_root)
    context: Dict[str, Any] = {}
    llm = None
    memory_manager: Optional[MemoryManager] = None
    memory_loaded = False

    for idx, step in enumerate(steps, start=1):
        action = step.get("action")
        step_id = step.get("id") or f"step-{idx}"
        if status_writer:
            status_writer(
                {
                    "event": "step_start",
                    "workflow_id": workflow_id,
                    "run_id": workflow_run_id,
                    "step_id": step_id,
                    "step_index": idx,
                    "action": action,
                }
            )
        if action == "analyze.structure":
            target = step.get("target")
            context[step.get("output", "module_map")] = _select_module_map(module_map, target)
        elif action == "analyze.modules":
            target = step.get("target")
            selected = _select_module_map(module_map, target)
            context[step.get("output", "module_list")] = [m["name"] for m in selected]
        elif action == "analyze.architecture":
            context[step.get("output", "architecture_model")] = {
                "components": [m["name"] for m in module_map],
                "summary": "Core modules and supporting utilities.",
            }
        elif action == "analyze.subsystem":
            target = (step.get("target") or "").strip().rstrip("/").lower()
            summary = next((m for m in module_map if m["name"].lower() == target), None)
            context[step.get("output", f"{target}_model")] = {
                "name": target,
                "summary": summary["summary"] if summary else "Subsystem summary.",
                "files": summary["files"] if summary else [],
            }
        elif action == "verify.constraints":
            key = step.get("output", "constraints_summary")
            context[key] = _build_constraints_summary()
        elif action == "document.generate":
            sections = step.get("template", {}).get("sections", [])
            module_docs = {}
            foreach_key = step.get("foreach")
            module_names = context.get(foreach_key) if foreach_key else None
            if not module_names:
                module_names = [module["name"] for module in module_map]
            for module in module_map:
                if module["name"] not in module_names:
                    continue
                module_docs[module["name"]] = _render_module_doc(
                    module,
                    sections,
                    require_traceability=require_traceability,
                )
            context["module_docs"] = module_docs
        elif action == "compare.files":
            a_path = str(step.get("a_path") or "")
            b_path = str(step.get("b_path") or "")
            max_chars = int(step.get("max_chars", 8000) or 8000)
            payload = _compare_files_payload(
                source_root=source_root,
                a_path=a_path,
                b_path=b_path,
                max_chars=max_chars,
            )
            context[step.get("output", "comparison")] = payload
        elif action == "llm.generate":
            instruction = step.get("instruction") or step.get("prompt") or ""
            instruction_from = step.get("instruction_from")
            if instruction_from:
                from_value = context.get(instruction_from)
                if isinstance(from_value, str):
                    instruction = from_value
                else:
                    instruction = json.dumps(from_value, ensure_ascii=False)

            context_keys = []
            if step.get("context_key"):
                context_keys.append(step.get("context_key"))
            if isinstance(step.get("context_keys"), list):
                context_keys.extend(step.get("context_keys"))
            context_keys = [str(key) for key in context_keys if str(key).strip()]
            if context_keys:
                context_payload = {key: context.get(key) for key in context_keys}
                context_json = json.dumps(context_payload, ensure_ascii=False, indent=2)
                max_chars = int(step.get("context_max_chars", 8000) or 0)
                if max_chars > 0 and len(context_json) > max_chars:
                    context_json = context_json[:max_chars].rstrip() + "..."
                instruction = f"{instruction}\n\nContext:\n{context_json}"

            use_tools = step.get("use_tools")
            if use_tools is None:
                use_tools = use_tools_default
            else:
                use_tools = bool(use_tools)
            memory_cfg = step.get("memory") or {}
            memory_query = step.get("memory_query") or memory_cfg.get("query")
            if memory_query is None and memory_cfg.get("query_from"):
                memory_query = context.get(str(memory_cfg.get("query_from")))
            if memory_query is not None and not isinstance(memory_query, str):
                memory_query = json.dumps(memory_query, ensure_ascii=False)

            if (use_tools or memory_query) and memory_manager is None:
                load_persisted = bool(
                    memory_cfg.get("load_persisted") or config.memory_policy.load_persisted_on_start
                )
                memory_manager = MemoryManager.from_config(config, load_persisted=load_persisted)
                memory_loaded = load_persisted
            elif memory_cfg.get("load_persisted") and memory_manager and not memory_loaded:
                memory_manager.load_persisted()
                memory_loaded = True

            memory_results = None
            if memory_query and memory_manager:
                limit = int(memory_cfg.get("limit", 5) or 5)
                levels = memory_cfg.get("levels")
                if levels is not None and not isinstance(levels, list):
                    levels = None
                min_score = float(memory_cfg.get("min_score", 0.1) or 0.1)
                memory_results = memory_manager.search(
                    memory_query,
                    limit=limit,
                    levels=[str(level) for level in levels] if levels else None,
                    min_score=min_score,
                )

            auto_boost = step.get("auto_boost")
            if auto_boost is None:
                auto_boost = auto_boost_default
            if auto_boost:
                boost_use_llm = bool(step.get("boost_use_llm", False))
                boost_llm = None
                if boost_use_llm:
                    if llm is None:
                        if config.llm.provider == "none":
                            raise ValueError("llm.generate requires llm.provider to be configured.")
                        llm = build_llm(config)
                    boost_llm = llm
                boost_result = run_booster(
                    instruction,
                    llm=boost_llm,
                    settings=settings,
                    source_root=source_root,
                    memory_manager=memory_manager,
                    language=booster_language,
                )
                boosted_prompt = (boost_result.get("boosted") or {}).get("boosted_prompt")
                if boosted_prompt:
                    instruction = str(boosted_prompt)
                context[step.get("boost_output", "boost_summary")] = boost_result

            if llm is None:
                if config.llm.provider == "none":
                    raise ValueError("llm.generate requires llm.provider to be configured.")
                llm = build_llm(config)

            tool_router = None
            if use_tools:
                tool_router = build_default_tool_router(
                    source_root=source_root,
                    memory_manager=memory_manager,
                    pipeline_root=Path("storage") / "pipelines",
                    artifacts_root=Path("storage") / "artifacts",
                    include_tools=step.get("tools"),
                )

            runner = LLMToolRunner(llm, tool_router)
            thinking_mode = str(step.get("thinking_mode") or thinking_mode_default or "adaptive").lower()
            if thinking_mode not in {"fast", "adaptive", "deep"}:
                thinking_mode = thinking_mode_default
            max_thinking_tokens = step.get("max_thinking_tokens")
            if max_thinking_tokens is None:
                max_thinking_tokens = max_thinking_tokens_default
            temperature = step.get("temperature")
            if temperature is None:
                temperature = temperature_default
            if temperature is None:
                temperature = config.llm.temperature
            result = runner.run(
                instruction,
                memory_results=memory_results,
                use_tools=use_tools,
                thinking_mode=thinking_mode,
                max_thinking_tokens=max_thinking_tokens,
                temperature=float(temperature),
            )
            context[step.get("output", "llm_output")] = result
        if status_writer:
            status_writer(
                {
                    "event": "step_end",
                    "workflow_id": workflow_id,
                    "run_id": workflow_run_id,
                    "step_id": step_id,
                    "step_index": idx,
                    "action": action,
                }
            )

    artifacts = workflow.get("outputs", {}).get("artifacts", []) if workflow.get("outputs") else []
    storage_root = workflow.get("storage", {}).get("save_to", "storage/artifacts")
    storage_path = Path(storage_root)
    if output_root:
        storage_path = output_root
    if not storage_path.is_absolute():
        storage_path = ROOT / storage_path
    storage_path.mkdir(parents=True, exist_ok=True)

    written: List[Path] = []
    for artifact in artifacts:
        artifact_type = artifact.get("type", "artifact")
        name = artifact.get("name", workflow_id)
        fmt = artifact.get("format", "markdown")
        structure = artifact.get("structure")

        if fmt != "markdown":
            raise ValueError(f"Unsupported artifact format: {fmt}")

        if artifact_type == "analysis_report":
            content = _render_module_overview(context.get("module_map", module_map))
            output_path = storage_path / f"{artifact_type}_{name}.md"
            output_path.write_text(content, encoding="utf-8")
            written.append(output_path)
            _register_workflow_artifact(
                workflow_id=workflow_id,
                workflow_path=workflow.get("_path"),
                artifact_type=artifact_type,
                artifact_name=name,
                output_path=output_path,
                fmt=fmt,
                constraints=constraints,
            )
            continue

        if artifact_type == "llm_output":
            source_key = artifact.get("source_key") or artifact.get("from") or "llm_output"
            content = context.get(source_key, "")
            if not isinstance(content, str):
                content = json.dumps(content, ensure_ascii=False, indent=2)
            output_path = storage_path / f"{artifact_type}_{name}.md"
            output_path.write_text(content, encoding="utf-8")
            written.append(output_path)
            _register_workflow_artifact(
                workflow_id=workflow_id,
                workflow_path=workflow.get("_path"),
                artifact_type=artifact_type,
                artifact_name=name,
                output_path=output_path,
                fmt=fmt,
                constraints=constraints,
            )
            continue

        if artifact_type == "documentation" and structure == "per_module_file":
            module_docs = context.get("module_docs") or {}
            for module_name, content in module_docs.items():
                output_path = storage_path / f"{module_name}.md"
                output_path.write_text(content, encoding="utf-8")
                written.append(output_path)
                _register_workflow_artifact(
                    workflow_id=workflow_id,
                    workflow_path=workflow.get("_path"),
                    artifact_type=artifact_type,
                    artifact_name=module_name,
                    output_path=output_path,
                    fmt=fmt,
                    constraints=constraints,
                )
            continue

        if artifact_type == "documentation":
            content = _render_system_documentation(context)
            output_path = storage_path / f"{name}.md"
            output_path.write_text(content, encoding="utf-8")
            written.append(output_path)
            _register_workflow_artifact(
                workflow_id=workflow_id,
                workflow_path=workflow.get("_path"),
                artifact_type=artifact_type,
                artifact_name=name,
                output_path=output_path,
                fmt=fmt,
                constraints=constraints,
            )
            continue

    if not written and constraints.get("allow_suggestions") is False:
        pass

    if status_writer:
        status_writer(
            {
                "event": "workflow_complete",
                "workflow_id": workflow_id,
                "run_id": workflow_run_id,
                "artifacts": [str(path) for path in written],
            }
        )
    return written


def _workflow_uses_llm(workflow: Dict[str, Any]) -> bool:
    steps = workflow.get("steps") or []
    return any(
        isinstance(step, dict) and step.get("action") == "llm.generate"
        for step in steps
    )


def _run_workflows(args: argparse.Namespace, config: ChappieConfig) -> List[str]:
    workflow_paths = _resolve_workflow_paths(args)
    requested_ids = {item for item in (args.workflow_id or []) if item}
    output_root = Path(args.workflow_output_root) if args.workflow_output_root else None
    any_written = False
    matched = 0
    validation_errors: List[str] = []
    workflow_failures: List[str] = []
    skipped_llm_workflows: List[str] = []
    settings = load_settings(SETTINGS_PATH)
    workflow_defaults = get_workflow_defaults(settings)
    if _should_prompt_run_settings(args) and not args.workflow_validate_only:
        language = normalize_language(settings.get("language", "de"))
        workflow_defaults, save_defaults = _prompt_workflow_defaults(
            args,
            workflow_defaults,
            language,
        )
        if save_defaults:
            settings["workflow_defaults"] = workflow_defaults
            save_settings(settings, SETTINGS_PATH)

    for path in workflow_paths:
        workflow = _load_workflow_yaml(path)
        workflow_id = workflow.get("id")
        if requested_ids and workflow_id not in requested_ids:
            continue
        matched += 1

        if args.workflow_validate_only:
            try:
                _validate_workflow(workflow)
                print(f"[Workflow] {workflow_id}: valid")
            except Exception as exc:
                validation_errors.append(f"{workflow_id}: {exc}")
                print(f"[Workflow] {workflow_id}: invalid ({exc})")
            continue

        if getattr(args, "workflow_skip_llm", False) and _workflow_uses_llm(workflow):
            print(
                f"[Workflow] {workflow_id}: skipped by --workflow-skip-llm "
                "(LLM workflow)"
            )
            skipped_llm_workflows.append(str(workflow_id or path))
            continue

        source_path = workflow.get("inputs", {}).get("source", {}).get("path", ".")
        source_root = ROOT / source_path
        status_writer = None
        monitor = None
        workflow_run_id = _make_workflow_run_id(str(workflow_id or "workflow"))
        events_path = Path("storage") / "workflows" / workflow_run_id / "workflow_events.jsonl"

        def _writer(payload: Dict[str, Any]) -> None:
            _append_workflow_event(events_path, payload)

        status_writer = _writer
        if args.live_status and sys.stdout.isatty():
            interval = args.live_status_interval
            if interval is None:
                interval = _benchmark_live_interval(
                    lambda: _read_jsonl_file(events_path) if events_path else [],
                    samples=args.live_status_samples,
                )
            monitor = LiveStatusMonitor(
                pipeline_events=None,
                pipeline_manifest=None,
                workflow_events=events_path,
                interval=interval,
                samples=args.live_status_samples,
            )
            monitor.start()

        try:
            written = _run_workflow(
                workflow,
                source_root=source_root,
                output_root=output_root,
                config=config,
                workflow_defaults=workflow_defaults,
                status_writer=status_writer,
                workflow_run_id=workflow_run_id,
            )
        except Exception as exc:
            if status_writer and events_path:
                status_writer(
                    {
                        "event": "workflow_error",
                        "workflow_id": workflow_id,
                        "run_id": workflow_run_id,
                        "error": str(exc),
                    }
                )
            if requested_ids:
                raise
            workflow_failures.append(str(workflow_id or path))
            print(f"[Workflow] {workflow_id}: ERROR {exc}", file=sys.stderr)
            continue
        finally:
            if monitor:
                monitor.stop()
        print(f"[Workflow] {workflow_id}: wrote {len(written)} artifact(s)")
        for item in written:
            print(f"  {item}")
        if written:
            any_written = True

    if matched == 0:
        print("[Workflow] No workflows matched the requested filters.")
        return ["no-matching-workflow"]

    if args.workflow_validate_only:
        if validation_errors:
            raise RuntimeError("Workflow validation failed: " + " | ".join(validation_errors))
        return []

    if requested_ids and skipped_llm_workflows:
        return [f"workflow-skipped-llm:{item}" for item in skipped_llm_workflows]

    if any_written:
        print(f"[Workflow] Version registry: {_workflow_versions_path()}")
    if workflow_failures:
        print(
            "[Workflow] Completed with failures: " + ", ".join(workflow_failures),
            file=sys.stderr,
        )
    return workflow_failures


def _run_artifact_list(args: argparse.Namespace) -> None:
    if args.artifact_path:
        _print_rkc_artifact(Path(args.artifact_path))
        return

    root = Path(args.artifact_dir)
    if not root.exists():
        print(f"[Artifacts] Directory not found: {root}")
        return

    artifacts = sorted(root.glob("*.json"))
    if not artifacts:
        print(f"[Artifacts] No artifacts found in {root}")
        return

    for path in artifacts:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[Artifacts] Failed to read {path}: {exc}", file=sys.stderr)
            continue

        if args.artifact_type and payload.get("type") != args.artifact_type:
            continue
        if args.artifact_source and payload.get("source") != args.artifact_source:
            continue

        created_at = payload.get("created_at", "unknown")
        artifact_type = payload.get("type", "unknown")
        source = payload.get("source", "unknown")
        print("[Artifacts]", path, f"type={artifact_type}", f"source={source}", f"created_at={created_at}")


def _read_json_file(path: Path) -> Optional[Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _read_jsonl_file(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    entries: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except Exception:
            continue
        if isinstance(payload, dict):
            entries.append(payload)
    return entries


def _read_last_jsonl_event(path: Optional[Path]) -> Optional[Dict[str, Any]]:
    if not path or not path.exists():
        return None
    last = None
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except Exception:
                    continue
                if isinstance(payload, dict):
                    last = payload
    except Exception:
        return None
    return last


def _pipeline_status_snapshot(
    *,
    events_path: Optional[Path],
    manifest_path: Optional[Path],
) -> Dict[str, Any]:
    manifest = _read_json_file(manifest_path) if manifest_path else None
    if not isinstance(manifest, dict):
        manifest = {}
    last_event = _read_last_jsonl_event(events_path)
    steps_requested = manifest.get("steps_requested") or []
    steps_run = manifest.get("steps_run") or []
    steps_skipped = manifest.get("steps_skipped") or []
    current_step = None
    if last_event and last_event.get("step"):
        current_step = last_event.get("step")
    elif steps_run:
        current_step = steps_run[-1]
    return {
        "run_id": manifest.get("run_id"),
        "task": manifest.get("task"),
        "state": manifest.get("state") or "unknown",
        "steps_total": len(steps_requested) if steps_requested else None,
        "steps_done": len(steps_run) if steps_run else 0,
        "steps_skipped": len(steps_skipped) if steps_skipped else 0,
        "current_step": current_step,
        "last_event": (last_event or {}).get("event"),
        "last_timestamp": (last_event or {}).get("timestamp"),
    }


def _workflow_status_snapshot(*, events_path: Optional[Path]) -> Dict[str, Any]:
    if not events_path or not events_path.exists():
        return {"state": "idle"}
    events = _read_jsonl_file(events_path)
    if not events:
        return {"state": "idle"}
    last_event = events[-1]
    steps_total = None
    for event in events:
        if event.get("event") == "workflow_start" and event.get("steps_total") is not None:
            steps_total = event.get("steps_total")
            break
    steps_done = sum(1 for event in events if event.get("event") == "step_end")
    state = "running"
    if last_event.get("event") == "workflow_complete":
        state = "completed"
    if last_event.get("event") == "workflow_error":
        state = "error"
    return {
        "run_id": last_event.get("run_id"),
        "workflow_id": last_event.get("workflow_id"),
        "state": state,
        "steps_total": steps_total,
        "steps_done": steps_done,
        "current_step": last_event.get("step_id"),
        "last_event": last_event.get("event"),
        "last_timestamp": last_event.get("timestamp"),
    }


def _render_live_status(
    *,
    pipeline: Dict[str, Any],
    workflow: Dict[str, Any],
    interval: float,
    samples: int,
    spinner: str,
) -> str:
    pipe_step = pipeline.get("current_step") or "-"
    pipe_total = pipeline.get("steps_total")
    pipe_done = pipeline.get("steps_done", 0)
    pipe_progress = f"{pipe_done}/{pipe_total}" if pipe_total else f"{pipe_done}/-"
    pipe_state = pipeline.get("state", "idle")
    pipe_event = pipeline.get("last_event") or "-"
    pipe_stamp = pipeline.get("last_timestamp") or "-"

    wf_step = workflow.get("current_step") or "-"
    wf_total = workflow.get("steps_total")
    wf_done = workflow.get("steps_done", 0)
    wf_progress = f"{wf_done}/{wf_total}" if wf_total else f"{wf_done}/-"
    wf_state = workflow.get("state", "idle")
    wf_event = workflow.get("last_event") or "-"
    wf_stamp = workflow.get("last_timestamp") or "-"

    pipe_bar = format_progress_bar(current=pipe_done, total=pipe_total)
    wf_bar = format_progress_bar(current=wf_done, total=wf_total)
    lines = [
        f"[LIVE]{spinner} Pipeline: state={pipe_state} step={pipe_step} progress={pipe_progress}",
        f"[LIVE] Pipeline: {pipe_bar} last={pipe_event} at={pipe_stamp}",
        f"[LIVE]{spinner} Workflow: state={wf_state} step={wf_step} progress={wf_progress}",
        f"[LIVE] Workflow: {wf_bar} last={wf_event} at={wf_stamp}",
        f"[LIVE] Refresh: {interval:.2f}s (benchmark samples={samples})",
    ]
    return "\n".join(lines)


def _benchmark_live_interval(read_fn, *, samples: int) -> float:
    durations = []
    for _ in range(max(1, samples)):
        start = time.monotonic()
        read_fn()
        durations.append(time.monotonic() - start)
        time.sleep(0.05)
    avg = sum(durations) / len(durations)
    return max(0.5, min(5.0, avg * 4.0))


class LiveStatusMonitor:
    def __init__(
        self,
        *,
        pipeline_events: Optional[Path],
        pipeline_manifest: Optional[Path],
        workflow_events: Optional[Path],
        interval: float,
        samples: int,
    ) -> None:
        self.pipeline_events = pipeline_events
        self.pipeline_manifest = pipeline_manifest
        self.workflow_events = workflow_events
        self.interval = interval
        self.samples = samples
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._spinner_index = 0

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        while not self._stop.is_set():
            pipeline = _pipeline_status_snapshot(
                events_path=self.pipeline_events,
                manifest_path=self.pipeline_manifest,
            )
            workflow = _workflow_status_snapshot(events_path=self.workflow_events)
            self._spinner_index += 1
            print(
                _render_live_status(
                    pipeline=pipeline,
                    workflow=workflow,
                    interval=self.interval,
                    samples=self.samples,
                    spinner=spinner_frame(self._spinner_index),
                )
            )
            sys.stdout.flush()
            self._stop.wait(self.interval)


def _render_log_report(
    *,
    run_id: Optional[str],
    events: List[Dict[str, Any]],
    fatal_events: List[Dict[str, Any]],
    limit: int,
) -> str:
    lines = ["== Chappie Log Report =="]
    if run_id:
        lines.append(f"run_id: {run_id}")
    lines.append("")
    if not events:
        lines.append("Events: <none>")
    else:
        total = len(events)
        if limit > 0 and total > limit:
            events = events[-limit:]
            lines.append(f"Events (showing last {len(events)} of {total}):")
        else:
            lines.append(f"Events ({total}):")
        for event in events:
            stamp = event.get("timestamp", "unknown")
            event_type = event.get("event", "event")
            step = event.get("step")
            step_index = event.get("step_index")
            detail = event.get("error") or event.get("task")
            if step:
                lines.append(f"- {stamp} {event_type} step={step} idx={step_index}")
            else:
                lines.append(f"- {stamp} {event_type}")
            if detail:
                lines.append(f"  detail={detail}")

    if fatal_events:
        lines.append("")
        lines.append("Fatal errors:")
        for event in fatal_events:
            stamp = event.get("timestamp", "unknown")
            error_id = event.get("error_id", "unknown")
            message = event.get("message", "")
            lines.append(f"- {stamp} error_id={error_id} message={message}")
    return "\n".join(lines)


def _run_log_report(args: argparse.Namespace) -> None:
    pipeline_root = Path("storage") / "pipelines"
    run_id = args.log_run_id
    if not run_id:
        runs = _collect_recent_pipeline_runs(pipeline_root, limit=1)
        if runs:
            run_id = runs[0].get("run_id")
    events_path = Path(args.log_events_path) if args.log_events_path else None
    if not events_path and run_id:
        events_path = pipeline_root / run_id / "pipeline_events.jsonl"
    fatal_path = Path(args.log_fatal_path) if args.log_fatal_path else None
    if not fatal_path:
        fatal_path = Path("storage") / "errors" / "fatal_errors.jsonl"

    events = _read_jsonl_file(events_path) if events_path else []
    fatal_events = _read_jsonl_file(fatal_path) if fatal_path else []
    if run_id:
        fatal_events = [
            event
            for event in fatal_events
            if isinstance(event.get("context"), dict)
            and event.get("context", {}).get("run_id") == run_id
        ]
    report = _render_log_report(
        run_id=run_id,
        events=events,
        fatal_events=fatal_events,
        limit=args.log_limit,
    )
    print(report)


def _run_training_eval(args: argparse.Namespace) -> int:
    cmd = [sys.executable, str(ROOT / "scripts" / "training_eval.py")]
    mapping = [
        ("training_eval_report_a", "--report-a"),
        ("training_eval_report_b", "--report-b"),
        ("training_eval_eval_a", "--eval-a"),
        ("training_eval_eval_b", "--eval-b"),
        ("training_eval_workspace_a", "--workspace-a"),
        ("training_eval_workspace_b", "--workspace-b"),
        ("training_eval_out", "--out"),
    ]
    for attr, flag in mapping:
        value = getattr(args, attr, None)
        if value:
            cmd.extend([flag, str(value)])
    if getattr(args, "training_eval_allow_different_dataset", False):
        cmd.append("--allow-different-dataset")
    for attr, flag in (
        ("training_eval_max_avg_chars_delta", "--max-avg-chars-delta"),
        ("training_eval_max_avg_tokens_delta", "--max-avg-tokens-delta"),
        ("training_eval_max_records_delta", "--max-records-delta"),
        ("training_eval_max_text_records_delta", "--max-text-records-delta"),
    ):
        value = getattr(args, attr, None)
        if value is not None:
            cmd.extend([flag, str(value)])
    if getattr(args, "training_eval_strict", False):
        cmd.append("--strict")
    if getattr(args, "training_eval_no_strict", False):
        cmd.append("--no-strict")
    result = subprocess.run(cmd, check=False)
    return result.returncode


def _run_audit_bundle(args: argparse.Namespace) -> int:
    cmd = [sys.executable, str(ROOT / "scripts" / "audit_bundle.py")]
    mapping = [
        ("audit_bundle_run_id", "--run-id"),
        ("audit_bundle_workspace", "--workspace"),
        ("audit_bundle_output_dir", "--output-dir"),
    ]
    for attr, flag in mapping:
        value = getattr(args, attr, None)
        if value:
            cmd.extend([flag, str(value)])
    max_bytes = getattr(args, "audit_bundle_max_bytes", None)
    if max_bytes is not None:
        cmd.extend(["--max-bytes", str(max_bytes)])
    if getattr(args, "audit_bundle_include_large", False):
        cmd.append("--include-large")
    result = subprocess.run(cmd, check=False)
    return result.returncode


def _run_dataset_explorer(args: argparse.Namespace) -> int:
    cmd = [sys.executable, str(ROOT / "scripts" / "dataset_explorer.py")]
    for run_id in getattr(args, "dataset_explorer_run_id", []) or []:
        cmd.extend(["--run-id", str(run_id)])
    for workspace in getattr(args, "dataset_explorer_workspace", []) or []:
        cmd.extend(["--workspace", str(workspace)])
    latest = getattr(args, "dataset_explorer_latest", 0) or 0
    if latest:
        cmd.extend(["--latest", str(latest)])
    if getattr(args, "dataset_explorer_json", False):
        cmd.append("--json")
    out_path = getattr(args, "dataset_explorer_out", None)
    if out_path:
        cmd.extend(["--out", str(out_path)])
    result = subprocess.run(cmd, check=False)
    return result.returncode


def _should_use_dataset_explorer_tui(
    args: argparse.Namespace, interface_manager: Optional[InterfaceManager]
) -> bool:
    if not interface_manager:
        return False
    if getattr(args, "dataset_explorer_json", False):
        return False
    if getattr(args, "dataset_explorer_out", None):
        return False
    return True


def _run_dataset_explorer_tui(
    args: argparse.Namespace,
    interface_manager: InterfaceManager,
    settings: Dict[str, Any],
) -> int:
    pipeline_root = str(settings.get("pipeline_workspace_root") or "").strip()
    root_path = Path(pipeline_root) if pipeline_root else None
    run_ids = getattr(args, "dataset_explorer_run_id", []) or []
    workspaces = getattr(args, "dataset_explorer_workspace", []) or []
    latest = getattr(args, "dataset_explorer_latest", 0) or 0
    resolved = resolve_workspaces(
        run_ids=run_ids,
        workspaces=workspaces,
        latest=latest,
        root=root_path,
    )
    interface_manager.set_status_context("dataset-explorer")
    interface_manager.push(
        DatasetExplorerLayer(
            run_ids=run_ids,
            workspaces=workspaces,
            latest=latest,
            pipeline_root=root_path,
        )
    )
    interface_manager.render_to_stdout()
    return 0 if resolved else 1


def _has_nonzero_eval(entry: Dict[str, Any]) -> bool:
    eval_reports = entry.get("eval_reports") or []
    for report in eval_reports:
        summary = report.get("summary") or {}
        r_type = report.get("type")
        if r_type == "dataset_eval":
            if summary.get("records"):
                return True
            continue
        if r_type == "quality_gate":
            if summary.get("kept") or summary.get("total") or summary.get("dropped_duplicate"):
                return True
            continue
        for value in summary.values():
            if value not in (None, 0, 0.0, "", [], {}):
                return True
    return False


def _summarize_registry(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "exists": False, "entries": 0, "nonzero_eval": 0}

    payload = _read_json_file(path)
    if not isinstance(payload, list):
        return {
            "path": str(path),
            "exists": True,
            "entries": 0,
            "nonzero_eval": 0,
            "error": "unexpected_format",
        }

    entries = payload
    nonzero = sum(1 for entry in entries if _has_nonzero_eval(entry))
    last_run_id = entries[-1].get("run_id") if entries else None
    return {
        "path": str(path),
        "exists": True,
        "entries": len(entries),
        "nonzero_eval": nonzero,
        "last_run_id": last_run_id,
    }


def _load_dataset_version(path: Path) -> Optional[Dict[str, Any]]:
    payload = _read_json_file(path)
    if isinstance(payload, dict):
        return payload
    return None


def _extract_dataset_version_path(run: Dict[str, Any]) -> Optional[Path]:
    outputs = run.get("outputs") or {}
    candidate = outputs.get("dataset_version")
    if candidate:
        path = Path(str(candidate))
        if path.exists():
            return path
    workspace = run.get("workspace")
    if workspace:
        path = Path(str(workspace)) / "dataset_version.json"
        if path.exists():
            return path
    return None


def _collect_latest_dataset_versions(
    runs: List[Dict[str, Any]],
    *,
    limit: int = 2,
) -> List[Dict[str, Any]]:
    versions: List[Dict[str, Any]] = []
    for run in runs:
        path = _extract_dataset_version_path(run)
        if not path:
            continue
        payload = _load_dataset_version(path)
        if not payload:
            continue
        versions.append(
            {
                "run_id": run.get("run_id"),
                "path": str(path),
                "payload": payload,
            }
        )
        if len(versions) >= limit:
            break
    return versions


def _build_dataset_version_diff(
    runs: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    versions = _collect_latest_dataset_versions(runs, limit=2)
    if len(versions) < 2:
        return None
    newer = versions[0]
    older = versions[1]
    new_payload = newer["payload"]
    old_payload = older["payload"]
    new_hash = new_payload.get("dataset_sha256")
    old_hash = old_payload.get("dataset_sha256")
    new_records = new_payload.get("dataset_records")
    old_records = old_payload.get("dataset_records")
    new_bytes = new_payload.get("dataset_bytes")
    old_bytes = old_payload.get("dataset_bytes")
    records_delta = None
    bytes_delta = None
    if isinstance(new_records, int) and isinstance(old_records, int):
        records_delta = new_records - old_records
    if isinstance(new_bytes, int) and isinstance(old_bytes, int):
        bytes_delta = new_bytes - old_bytes
    return {
        "newer_run_id": newer.get("run_id"),
        "older_run_id": older.get("run_id"),
        "newer_path": newer.get("path"),
        "older_path": older.get("path"),
        "newer_hash": new_hash,
        "older_hash": old_hash,
        "hash_changed": bool(new_hash and old_hash and new_hash != old_hash),
        "newer_records": new_records,
        "older_records": old_records,
        "records_delta": records_delta,
        "newer_bytes": new_bytes,
        "older_bytes": old_bytes,
        "bytes_delta": bytes_delta,
    }


def _select_overview_outputs(outputs: Dict[str, Any]) -> Dict[str, Any]:
    keys = (
        "dataset_version",
        "eval_report",
        "training_ready_units",
        "trained_model",
        "pipeline_summary",
        "artifact",
    )
    summary: Dict[str, Any] = {}
    for key in keys:
        value = outputs.get(key)
        if value:
            summary[key] = value
    return summary


def _collect_recent_pipeline_runs(root: Path, limit: int) -> List[Dict[str, Any]]:
    if limit <= 0 or not root.exists():
        return []

    runs = [path for path in root.iterdir() if path.is_dir()]
    runs.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    summaries: List[Dict[str, Any]] = []
    for run_path in runs[:limit]:
        manifest_path = run_path / "pipeline_manifest.json"
        summary: Dict[str, Any] = {"run_id": run_path.name, "workspace": str(run_path)}
        if manifest_path.exists():
            payload = _read_json_file(manifest_path)
            if isinstance(payload, dict):
                summary["run_id"] = payload.get("run_id", run_path.name)
                summary["task"] = payload.get("task")
                summary["state"] = payload.get("state")
                summary["steps_run"] = payload.get("steps_run") or []
                outputs = payload.get("outputs") or {}
                if isinstance(outputs, dict):
                    summary["outputs"] = _select_overview_outputs(outputs)
        summaries.append(summary)

    return summaries


def _can_import(module_name: str) -> bool:
    try:
        __import__(module_name)
        return True
    except Exception:
        return False


def _render_project_overview(overview: Dict[str, Any]) -> str:
    lines = ["== Chappie Project Overview =="]
    lines.append(f"Root: {overview.get('root')}")
    lines.append(f"LLM provider: {overview.get('llm_provider')}")
    lines.append(f"LLM model id: {overview.get('llm_model_id')}")
    lines.append(f"RKC enabled: {overview.get('rkc_enabled')}")

    docs = overview.get("docs") or []
    lines.append("Docs:")
    for doc in docs:
        lines.append(f"- {doc}")

    inventory = overview.get("inventory")
    lines.append(f"Inventory: {inventory if inventory else 'missing'}")

    registry = overview.get("registry") or {}
    if registry.get("exists"):
        lines.append(
            "Registry: "
            f"entries={registry.get('entries')} nonzero_eval={registry.get('nonzero_eval')} "
            f"last_run_id={registry.get('last_run_id')}"
        )
    else:
        lines.append(f"Registry: missing ({registry.get('path')})")

    curator = overview.get("external_curator") or {}
    lines.append(
        "External curator: "
        f"path={curator.get('path')} exists={curator.get('exists')}"
    )

    deps = overview.get("optional_deps") or {}
    if deps:
        lines.append("Optional deps:")
        for name, available in deps.items():
            lines.append(f"- {name}: {'ok' if available else 'missing'}")

    runs = overview.get("recent_runs") or []
    lines.append(f"Recent pipeline runs (limit={overview.get('runs_limit')}):")
    if not runs:
        lines.append("- <none>")
    for run in runs:
        lines.append(
            f"- run_id={run.get('run_id')} task={run.get('task')} state={run.get('state')}"
        )
        outputs = run.get("outputs") or {}
        if outputs:
            lines.append(f"  outputs={list(outputs.keys())}")
    lineage = overview.get("dataset_version_diff")
    if lineage:
        hash_state = "changed" if lineage.get("hash_changed") else "same"
        records_delta = lineage.get("records_delta")
        bytes_delta = lineage.get("bytes_delta")
        lines.append(
            "Dataset lineage (last two versions): "
            f"{lineage.get('older_run_id')} -> {lineage.get('newer_run_id')} "
            f"hash={hash_state} records_delta={records_delta} bytes_delta={bytes_delta}"
        )
    else:
        lines.append("Dataset lineage (last two versions): <insufficient data>")
    return "\n".join(lines)


def _run_project_overview(
    args: argparse.Namespace,
    config: ChappieConfig,
    *,
    save_artifact: bool = False,
) -> None:
    docs = [
        "README.md",
        "BENUTZER_DOKUMENTATION.md",
        "ENTWICKLER_DOKUMENTATION.md",
        "CHAPPIE_PROJEKT_DOKUMENTATION.md",
        "CHAPPIE_INVENTORY.md",
    ]
    docs_present = [doc for doc in docs if (ROOT / doc).exists()]
    inventory_path = ROOT / "CHAPPIE_INVENTORY.md"
    pipeline_root = ROOT / "storage" / "pipelines"
    registry_path = Path(args.registry_path)
    if args.pipeline_curator_root:
        curator_path = Path(args.pipeline_curator_root)
    else:
        curator_path = ROOT / "custom-llm-lab" / "data_curator"

    overview = {
        "root": str(ROOT),
        "llm_provider": config.llm.provider,
        "llm_model_id": config.llm.model_id,
        "rkc_enabled": config.rkc.enabled,
        "docs": docs_present,
        "inventory": str(inventory_path) if inventory_path.exists() else None,
        "registry": _summarize_registry(registry_path),
        "external_curator": {"path": str(curator_path), "exists": curator_path.exists()},
        "recent_runs": _collect_recent_pipeline_runs(pipeline_root, args.overview_limit),
        "runs_limit": args.overview_limit,
        "optional_deps": {
            "duckdb": _can_import("duckdb"),
            "langdetect": _can_import("langdetect"),
            "pdftotext": bool(shutil.which("pdftotext")),
            "tesseract": bool(shutil.which("tesseract")),
            "ffmpeg": bool(shutil.which("ffmpeg")),
        },
    }
    overview["dataset_version_diff"] = _build_dataset_version_diff(overview["recent_runs"])

    output = _render_project_overview(overview)
    print(output)

    if save_artifact:
        from artifacts.artifact import Artifact
        from artifacts.persistence import save_artifact

        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        artifact = Artifact(
            artifact_type="project_overview",
            artifact_id=f"{timestamp}_{uuid.uuid4().hex[:8]}",
            content=overview,
            source="overview",
            metadata={"created_at": timestamp},
        )
        path = save_artifact(artifact)
        print(f"[Overview] Saved: {path}")


def _run_model_registry(args: argparse.Namespace) -> None:
    path = Path(args.registry_path)
    if not path.exists():
        print(f"[Registry] Not found: {path}")
        return

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[Registry] Failed to read {path}: {exc}", file=sys.stderr)
        return

    if not isinstance(payload, list):
        print(f"[Registry] Unexpected format in {path}")
        return

    entries = payload
    if args.registry_run_id:
        entries = [e for e in entries if e.get("run_id") == args.registry_run_id]
    if args.registry_model_id:
        entries = [e for e in entries if e.get("model_id") == args.registry_model_id]
    if args.registry_nonzero:
        entries = [e for e in entries if _has_nonzero_eval(e)]
    if args.registry_limit:
        entries = entries[-args.registry_limit :]

    if not entries:
        print("[Registry] No entries matched.")
        return

    for entry in entries:
        run_id = entry.get("run_id", "unknown")
        model_id = entry.get("model_id") or "unknown"
        output_dir = entry.get("output_dir") or "unknown"
        dataset_version = entry.get("dataset_version") or "none"
        print(f"[Registry] run_id={run_id} model_id={model_id}")
        print(f"  output={output_dir}")
        print(f"  dataset_version={dataset_version}")
        eval_reports = entry.get("eval_reports") or []
        if eval_reports:
            for report in eval_reports:
                r_type = report.get("type", "unknown")
                summary = report.get("summary") or {}
                if r_type == "dataset_eval":
                    top_langs = summary.get("top_languages") or []
                    print(
                        "  eval(dataset): "
                        f"records={summary.get('records')} avg_chars={summary.get('avg_chars')} "
                        f"avg_tokens={summary.get('avg_tokens')} top_langs={top_langs}"
                    )
                elif r_type == "quality_gate":
                    print(
                        "  eval(quality): "
                        f"kept={summary.get('kept')} total={summary.get('total')} "
                        f"dropped_duplicate={summary.get('dropped_duplicate')}"
                    )


def main() -> int:
    # All runtime defaults, task state and helper paths are project-relative.
    # Anchor direct invocations (for example ``python /path/scripts/run_chappie.py``)
    # just as the tmux launcher already does.
    os.chdir(ROOT)
    args = parse_args()
    configure_logging(
        level=args.log_level,
        json_format=args.log_json,
        log_file=args.log_file,
    )

    # ------------------------------------------------------------
    # Lifecycle bootstrap
    # ------------------------------------------------------------
    lifecycle = LifecycleManager()
    validation_only = args.mode == "workflow" and args.workflow_validate_only
    diagnostics_state = _load_diagnostics_state()
    if not validation_only and _should_run_diagnostics(diagnostics_state):
        _run_self_diagnostics(diagnostics_state)
    if not validation_only:
        _mark_run_start(diagnostics_state, args.mode)
    provider = _ensure_llm_provider_file(DEFAULT_LLM_PROVIDER_PATH, DEFAULT_LLM_PROVIDER)
    config_path = args.config
    if config_path is None:
        config_path = str(_ensure_default_config(DEFAULT_CONFIG_PATH))
    config = load_config(config_path, env_prefix=args.config_env_prefix)
    config = _maybe_override_llm_provider(config, provider)
    if args.profile:
        config = apply_profile(config, args.profile)
    else:
        config = _maybe_apply_jetson_profile(args, config)
    if not args.allow_cpu and config.llm.provider == "transformers":
        device = (config.llm.device or "auto").strip().lower()
        if device in {"", "auto", "cpu"}:
            config = config.model_copy(
                update={"llm": config.llm.model_copy(update={"device": "cuda"})}
            )
    settings = load_settings(SETTINGS_PATH)
    log_router = LogRouter.from_settings(settings)
    _run_integrity_check(settings, log_router)
    interface_manager = _build_interface_manager(settings=settings, mode=args.mode, args=args)
    if interface_manager:
        interface_manager.update_status_payload(_status_payload(config, settings))
    _ensure_access_guard(args, settings)
    error_policy = _build_error_policy(settings)
    error_reporter = ErrorReporter(policy=error_policy)
    capsule_store = CapsuleStore()
    recovery_manager = RecoveryManager(
        capsule_store=capsule_store,
        gpu_overload_limit=error_policy.gpu_overload_limit,
    )
    capsule_store.save(CoreCapsule.from_config(config))
    if not args.allow_cpu:
        gpu_optional_modes = {
            "log-report",
            "overview",
            "memory-stats",
            "memory-query",
            "artifacts",
            "model-registry",
            "llm-download",
            "llm-interface",
            "llm-front",
            "rkc",
            "rkc-artifacts",
            "training-eval",
            "dataset-explorer",
            "access-guard-ca",
        }
        use_torch = config.llm.provider == "transformers"
        llama_binary = config.llm.llama_cpp_binary if config.llm.provider == "llama_cpp" else None
        if args.mode not in gpu_optional_modes and not _gpu_available(
            use_torch=use_torch,
            llama_binary=llama_binary,
        ):
            raise RuntimeError("GPU not available. Use --allow-cpu to continue.")
    llm_doctor_state = _load_llm_doctor_state()
    if not args.workflow_validate_only and _should_run_llm_doctor(
        llm_doctor_state, config, settings
    ):
        _run_llm_doctor(
            config,
            llm_doctor_state,
            allow_remote_model=bool(settings.get("llm_doctor_allow_download", False)),
        )
    constraints = ConstraintKernel()
    chappie = None

    if args.rkc_enabled is not None:
        config = config.model_copy(
            update={"rkc": config.rkc.model_copy(update={"enabled": args.rkc_enabled})}
        )
    elif args.mode == "rkc":
        config = config.model_copy(update={"rkc": config.rkc.model_copy(update={"enabled": True})})

    exit_reason = "completed"
    exit_exception = None

    try:
        # --------------------------------------------------------
        # Core initialization
        # --------------------------------------------------------
        chappie = ChappieCore(
            config=config,
            constraints=constraints,
            lifecycle=lifecycle,
        )
        chappie.initialize()
        if not validation_only:
            _mark_run_activity(diagnostics_state)

        # --------------------------------------------------------
        # Mode dispatch
        # --------------------------------------------------------
        if args.mode == "cli":
            cli = ChappieCLI(core=chappie, interface_manager=interface_manager)
            cli_result = cli.run()
            if cli_result == "user_interrupt":
                exit_reason = "user_interrupt"
            elif cli_result == "shutdown":
                exit_reason = "shutdown"
            elif cli_result == "error":
                exit_reason = "exception"
                exit_exception = cli.last_error or "cli_error"
                error_id = error_reporter.report_fatal(
                    exit_exception,
                    context=ErrorContext(mode="cli", source="cli"),
                )
                recovery_manager.record_fatal(
                    error_id=error_id,
                    gpu_overload=is_gpu_overload_error(exit_exception),
                )
        elif args.mode == "rkc":
            _run_rkc_mode(args, config)
        elif args.mode == "rkc-artifacts":
            _list_rkc_artifacts(args, config)
        elif args.mode == "llm-download":
            _run_llm_download(args, config)
        elif args.mode == "llm-interface":
            _run_llm_interface(args, config, settings)
        elif args.mode == "llm-front":
            cli = ChappieCLI(core=chappie, interface_manager=interface_manager)
            if args.llm_front_force:
                cli.settings["llm_front_enabled"] = True
            llm_result = cli._run_llm_front()
            if llm_result == "shutdown":
                exit_reason = "shutdown"
            elif llm_result in {"quit", "help"}:
                exit_reason = "completed"
        elif args.mode == "llm-pipeline":
            benchmark_overrides: Dict[str, Any] = {}
            recovery_overrides: Dict[str, Any] = {}
            recommendation = BenchmarkRunner(recovery_manager.state).recommend_for_pipeline()
            if recommendation.overrides:
                benchmark_overrides = recommendation.overrides
                if recommendation.reasons:
                    print(
                        "[Benchmark] Overrides:",
                        ", ".join(f"{k}={v}" for k, v in benchmark_overrides.items()),
                    )
            if recovery_manager.state.keep_in_ram:
                recovery_overrides["keep_in_ram"] = True
            _run_llm_pipeline(
                args,
                config,
                error_reporter=error_reporter,
                recovery_manager=recovery_manager,
                benchmark_overrides=benchmark_overrides,
                recovery_overrides=recovery_overrides,
                interface_manager=interface_manager,
            )
        elif args.mode == "memory-stats":
            _run_memory_stats(config)
        elif args.mode == "memory-query":
            _run_memory_query(args)
        elif args.mode == "workflow":
            workflow_failures = _run_workflows(args, config)
            if workflow_failures:
                raise RuntimeError(
                    "Workflow batch completed with failures: "
                    + ", ".join(workflow_failures)
                )
        elif args.mode == "assistant-builder":
            _run_assistant_builder(args)
        elif args.mode == "artifacts":
            _run_artifact_list(args)
        elif args.mode == "model-registry":
            _run_model_registry(args)
        elif args.mode == "boost":
            _run_boost_mode(args, config)
        elif args.mode == "overview":
            _run_project_overview(args, config, save_artifact=args.overview_save)
        elif args.mode == "log-report":
            _run_log_report(args)
        elif args.mode == "audit-bundle":
            exit_code = _run_audit_bundle(args)
            if exit_code != 0:
                raise RuntimeError(f"audit-bundle exit code {exit_code}")
        elif args.mode == "dataset-explorer":
            if _should_use_dataset_explorer_tui(args, interface_manager):
                exit_code = _run_dataset_explorer_tui(args, interface_manager, settings)
            else:
                exit_code = _run_dataset_explorer(args)
            if exit_code != 0:
                raise RuntimeError(f"dataset-explorer exit code {exit_code}")
        elif args.mode == "training-eval":
            exit_code = _run_training_eval(args)
            if exit_code != 0:
                raise RuntimeError(f"training-eval exit code {exit_code}")
        elif args.mode == "access-guard-ca":
            _run_access_guard_ca(args, settings)
        else:
            raise RuntimeError(f"Unsupported mode: {args.mode}")

    except KeyboardInterrupt:
        print("\n[Chappie] Shutdown requested by user.")
        exit_reason = "user_interrupt"

    except Exception as exc:
        print(f"[Chappie] Fatal error: {exc}", file=sys.stderr)
        exit_reason = "exception"
        exit_exception = str(exc)
        error_id = error_reporter.report_fatal(
            exit_exception,
            exc=exc,
            context=ErrorContext(mode=args.mode, source="run_chappie"),
        )
        recovery_manager.record_fatal(
            error_id=error_id,
            gpu_overload=is_gpu_overload_error(exit_exception),
        )
        if args.debug:
            raise

    finally:
        if not validation_only:
            _mark_run_end(diagnostics_state, reason=exit_reason, exception=exit_exception)
        if args.mode == "llm-pipeline" and exit_reason == "completed":
            recovery_manager.reset_gpu_overload()
        if chappie is not None:
            chappie.shutdown()

    if exit_reason == "exception":
        return 1
    if exit_reason == "user_interrupt":
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
