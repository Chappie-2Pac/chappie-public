from __future__ import annotations

import ftplib
import ctypes
import html
import http.cookiejar
import json
import os
import re
import shutil
import shlex
import signal
import site
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import fnmatch
import hashlib
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from artifacts.artifact import Artifact
from artifacts.persistence import save_artifact
from chappie_core.benchmark import BenchmarkRunner
from chappie_core.download_backends import enqueue_magnet, resolve_backend
from chappie_core.error_reporting import ErrorContext, ErrorReporter
from chappie_core.network_policy import (
    NetworkPolicy,
    build_network_opener,
    load_network_policy,
    open_network_url,
)
from chappie_core.lock_registry import LockHandle, LockRegistry, LockTimeout
from chappie_core.recovery import RecoveryManager, is_gpu_overload_error
from chappie_core.search_providers import SearxNGProvider
from chappie_core.media_validator import VIDEO_EXTENSIONS, build_media_denylist
from chappie_core.pipeline_builder import MEDIA_AUDIO_EXT, MEDIA_VIDEO_EXT
from chappie_core.training_adapter import (
    build_training_plan,
    collect_training_status,
    export_training_manifest,
    write_training_report,
)
from reasoning.rkc import ReflexiveKnowledgeCurriculum
from chappie_core.fast_transcriber import FastTranscriberConfig, transcribe_candidates
from chappie_core.transcribe_tuner import (
    detect_gpu_memory_gb,
    recommend_faster_whisper_settings,
)
from chappie_core.transcribe_utils import faster_whisper_supports_batch_size
from chappie_core.lineage import compute_lineage_id
from chappie_core.tool_resolution import rust_engine_path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_STEP_ORDER = [
    "search",
    "download",
    "scan",
    "manifest",
    "classify",
    "verify",
    "build",
    "transcribe",
    "extract",
    "chunk",
    "dedup",
    "teach",
    "init_db",
    "ingest_units",
    "export_ready",
    "quality",
    "evaluate",
    "wrap",
    "train",
]

OPENWEB_RESULT_LIMIT = 25

SKIP_DIR_NAMES = {
    ".git",
    ".cache",
    "__pycache__",
    ".venv",
    "node_modules",
}

DATASET_DIFF_MAX_RECORDS = 100_000
DATASET_VERSION_INDEX_PATH = ROOT / "storage" / "dataset_versions.jsonl"
RUN_MODEL_INDEX_PATH = ROOT / "storage" / "run_model_index.jsonl"
DATASET_VERSION_INDEX_PATH = ROOT / "storage" / "dataset_versions.jsonl"
EVAL_MAX_RECORDS_DEFAULT = 20_000

EXTERNAL_STEPS = {
    "classify",
    "verify",
    "build",
    "extract",
    "chunk",
    "dedup",
    "init_db",
    "ingest_units",
    "wrap",
}


def _make_run_id() -> str:
    timestamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    return f"{timestamp}_{uuid.uuid4().hex[:8]}"


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _default_curator_root() -> Path:
    return ROOT / "custom-llm-lab" / "data_curator"


def _append_dataset_version_index(
    payload: Dict[str, Any], *, index_path: Optional[Path] = None
) -> None:
    target = index_path or DATASET_VERSION_INDEX_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _append_run_model_index(
    payload: Dict[str, Any], *, index_path: Optional[Path] = None
) -> None:
    target = index_path or RUN_MODEL_INDEX_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


@dataclass
class PipelineSpec:
    task: str
    search_terms: List[str] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)
    curator_root: Path = field(default_factory=_default_curator_root)
    workspace_root: Path = field(default_factory=lambda: Path("storage") / "pipelines")
    run_id: Optional[str] = None
    error_reporter: Optional[ErrorReporter] = None
    recovery_manager: Optional[RecoveryManager] = None
    benchmark_overrides: Dict[str, Any] = field(default_factory=dict)
    recovery_overrides: Dict[str, Any] = field(default_factory=dict)
    event_callback: Optional[Callable[[Dict[str, Any]], None]] = None
    steps: Optional[List[str]] = None
    start_at: Optional[str] = None
    stop_after: Optional[str] = None
    search_provider: str = "none"
    searx_url: Optional[str] = None
    qb_url: Optional[str] = None
    qb_username: Optional[str] = None
    qb_password: Optional[str] = None
    qb_plugins: str = "all"
    qb_category: str = "all"
    qb_download_dir: Optional[Path] = None
    qb_cli_command: Optional[str] = None
    qb_cli_timeout: int = 30
    ftp_host: Optional[str] = None
    ftp_port: int = 21
    ftp_user: Optional[str] = None
    ftp_password: Optional[str] = None
    ftp_base_dir: str = "/"
    ftp_max_depth: int = 3
    ftp_timeout: int = 20
    ftp_max_results: int = 200
    ftp_seed_hosts: List[str] = field(default_factory=list)
    archie_url: Optional[str] = None
    archie_timeout: int = 20
    archie_max_results: int = 200
    gopher_host: Optional[str] = None
    gopher_port: int = 70
    gopher_selector: str = ""
    gopher_timeout: int = 20
    gopher_max_results: int = 200
    gopher_seed_hosts: List[str] = field(default_factory=list)
    veronica_host: Optional[str] = None
    veronica_port: int = 70
    veronica_selector: str = ""
    veronica_timeout: int = 20
    veronica_max_results: int = 200
    veronica_seed_hosts: List[str] = field(default_factory=list)
    inbox_dir: Optional[Path] = None
    inbox_only: bool = False
    allow_torrents: bool = False
    download_enabled: bool = False
    download_search_results: bool = False
    download_max_bytes: int = 50 * 1024 * 1024
    download_backend: str = "auto"
    download_wait: bool = True
    download_seed: bool = False
    download_seed_ratio: float = 0.02
    download_seed_time_min: int = 15
    download_upload_kbps: int = 200
    download_cache_mode: str = "off"
    download_cache_dir: Optional[Path] = None
    transmission_host: Optional[str] = None
    transmission_port: Optional[int] = None
    transmission_user: Optional[str] = None
    transmission_pass: Optional[str] = None
    auto_verify: bool = False
    # Explicit operator approval for a source folder.  This can replace a
    # per-unit review decision only after all deterministic export gates pass;
    # it is never a semantic-quality claim.
    operator_curated_sources: bool = False
    allow_cpu: bool = False
    search_score_enabled: bool = True
    search_score_mode: str = "rank"
    search_score_min: float = 0.0
    search_score_top_k: int = 0
    allow_patterns: List[str] = field(default_factory=list)
    deny_patterns: List[str] = field(default_factory=list)
    allowlist_file: Optional[Path] = None
    denylist_file: Optional[Path] = None
    scan_language_map: Optional[str] = None
    scan_languages: List[str] = field(default_factory=list)
    scan_language_include_unknown: bool = False
    training_script: Optional[Path] = None
    training_engine: Optional[str] = None
    training_model_id: Optional[str] = None
    training_dataset: Optional[str] = None
    training_output_dir: Optional[Path] = None
    training_allow_download: bool = False
    lite_mode: bool = False
    # The historical custom curator extractor talks to a hard-coded Ollama
    # model. It is a private, unsupported archive backend; the normal full
    # pipeline uses the deterministic builder and the public release omits
    # the archived extractor files.
    external_teach_extractor: bool = False
    manifest_enabled: bool = True
    manifest_hash_limit_bytes: int = 5 * 1024 * 1024
    license_notes: List[str] = field(default_factory=list)
    quality_enabled: bool = False
    quality_min_chars: int = 200
    quality_max_chars: int = 4000
    quality_lang: Optional[str] = None
    quality_keywords_from_dataset: bool = False
    quality_keyword_field: str = "keywords"
    quality_keyword_min_hits: int = 1
    evaluation_enabled: bool = False
    evaluation_max_records: int = EVAL_MAX_RECORDS_DEFAULT
    teaching_gold_path: Optional[Path] = None
    teaching_gold_manual_review_path: Optional[Path] = None
    resume: bool = False
    transcribe_enabled: bool = False
    transcribe_engine: str = "auto"
    transcribe_model: str = "small"
    transcribe_language: Optional[str] = None
    transcribe_quality_preset: str = "balanced"
    transcribe_prefer_subtitles: bool = False
    transcribe_subtitle_policy: str = ""
    transcribe_subtitle_quality_check: bool = False
    transcribe_subtitle_min_chars: int = 200
    transcribe_subtitle_min_words: int = 0
    transcribe_subtitle_min_alnum_ratio: float = 0.0
    transcribe_subtitle_max_repeat_line_ratio: float = 0.0
    transcribe_subtitle_audit: bool = False
    transcribe_subtitle_audit_threshold: float = 0.85
    transcribe_subtitle_audit_output: Optional[Path] = None
    transcribe_subtitle_missing_path: Optional[Path] = None
    transcribe_subtitle_audit_fallback: bool = False
    transcribe_auto_language: bool = False
    transcribe_language_map: Optional[str] = None
    transcribe_language_detect_model: str = "tiny"
    transcribe_language_detect_seconds: int = 30
    transcribe_device: str = "auto"
    transcribe_max_chars: int = 200_000
    transcribe_faster_whisper_batch_size: int = 0
    transcribe_faster_whisper_beam_size: int = 0
    transcribe_faster_whisper_compute_type: str = "float32"
    transcribe_faster_whisper_cpu_threads: int = 0
    transcribe_faster_whisper_vad_filter: bool = False
    transcribe_auto_tune: bool = False
    transcribe_language_order: List[str] = field(default_factory=list)
    transcribe_ocr_pdf: bool = False
    transcribe_ocr_engine: str = "tesseract"
    transcribe_ocr_lang: str = "eng"
    transcribe_ocr_tessdata: Optional[str] = None
    transcribe_ocr_policy: str = ""
    transcribe_pdf_images: bool = False
    transcribe_pdf_images_dir: Optional[Path] = None
    fast_transcribe_enabled: bool = True
    fast_transcribe_model_id: str = "base"
    fast_transcribe_compute_type: str = "float32"
    fast_transcribe_beam_size: int = 5
    fast_transcribe_temperature: float = 0.2
    fast_transcribe_chunk_length: float = 30.0
    fast_transcribe_batch_size: int = 3
    fast_transcribe_deny_keywords: List[str] = field(default_factory=list)
    fast_transcribe_preextract: Optional[bool] = None
    fast_transcribe_preextract_workers: int = 2
    fast_transcribe_preextract_hwaccel: str = "auto"
    fast_transcribe_preextract_keep: bool = False
    fast_transcribe_preextract_allow_fallback: bool = False
    fast_transcribe_preextract_dir: Optional[Path] = None
    chunk_engine: str = "rust"
    chunk_engine_bin: Optional[Path] = None
    chunk_tokenizer_json: Optional[Path] = None
    code_max_lines: Optional[int] = None
    code_overlap_lines: Optional[int] = None
    dedup_engine: str = "rust"
    dedup_engine_bin: Optional[Path] = None
    parquet_mirror: bool = False
    parquet_mirror_dir: Optional[Path] = None
    performance_preset: str = "auto"
    performance_large_run_threshold: int = 200
    progressive_enabled: bool = True
    locks_enabled: bool = True
    lock_wait_seconds: Optional[int] = 300
    lock_stale_seconds: int = 3600
    auto_denylist: bool = True
    auto_denylist_path: Optional[Path] = None
    ffprobe_binary: str = "ffprobe"
    teach_llm_enabled: bool = False
    teach_llm_provider: Optional[str] = None
    teach_llm_model_path: Optional[str] = None
    teach_llm_model_id: Optional[str] = None
    teach_llm_llama_binary: Optional[str] = None
    teach_llm_device: str = "auto"
    teach_llm_quantization: str = "none"
    teach_llm_max_gpu_memory_gb: Optional[float] = None
    teach_llm_context_length: int = 4096
    teach_llm_gpu_layers: int = 20
    teach_llm_threads: int = 4
    teach_llm_max_new_tokens: int = 512
    teach_llm_max_output_chars: int = 4000
    teach_llm_temperature: float = 0.2
    teach_llm_thinking_mode: str = "fast"
    teach_llm_require_quote: bool = True
    teach_llm_quote_min_words: int = 4
    teach_llm_max_retries: int = 2
    teach_llm_languages: List[str] = field(default_factory=lambda: ["de", "en"])
    teach_llm_max_units: int = 0
    teach_llm_boost_mode: str = "auto"
    teach_llm_boost_use_llm: bool = False
    teach_llm_boost_language: Optional[str] = None
    teach_quality_enabled: bool = False
    teach_quality_min_instruction_chars: int = 10
    teach_quality_min_input_chars: int = 120
    teach_quality_min_output_chars: int = 60
    teach_quality_max_output_chars: int = 4000
    teach_quality_min_bullets: int = 2
    teach_quality_max_bullets: int = 12
    teach_quality_min_overlap: float = 0.35
    teach_quality_max_output_ratio: float = 1.15
    teach_quality_dedup: bool = True
    # A quality gate that rejects every unit must never silently export the
    # unfiltered input.  The escape hatch is intentionally explicit and is
    # recorded in the run statistics when used.
    teach_quality_allow_fallback: bool = False
    teach_quality_preset: Optional[str] = None
    curriculum_enabled: bool = False
    rkc_enabled: bool = False
    rkc_version: str = "draft"
    rkc_require_human_review: bool = True
    rkc_capture_decisions: bool = True
    rkc_min_quality: float = 0.6
    rkc_min_engineering_value: float = 0.6
    rkc_min_curriculum_level: int = 1
    rkc_max_curriculum_level: int = 5
    training_extra_args: List[str] = field(default_factory=list)
    network_policy: Optional[NetworkPolicy] = None


@dataclass
class AsyncStep:
    step: str
    index: int
    thread: threading.Thread
    started_at: float
    error: Optional[BaseException] = None


class SkipStep(Exception):
    def __init__(self, step: str) -> None:
        super().__init__(f"skip_step:{step}")
        self.step = step


class DataCurationPipeline:
    def __init__(self, spec: PipelineSpec) -> None:
        self.spec = spec
        # Child curator processes run with the per-run workspace as cwd.  Keep
        # the configured project path absolute so a documented relative
        # --pipeline-curator-root remains valid in those subprocesses.
        self.spec.curator_root = self.spec.curator_root.expanduser().resolve()
        self.run_id = spec.run_id or _make_run_id()
        self.workspace = spec.workspace_root.expanduser().resolve() / self.run_id
        self.downloads_dir = self.workspace / "downloads"
        self.manifest_path = self.workspace / "pipeline_manifest.json"
        self.events_path = self.workspace / "pipeline_events.jsonl"
        self.created_at = _now_iso()
        self.outputs: Dict[str, str] = {}
        self.steps_run: List[str] = []
        self.steps_skipped: List[str] = []
        self.stats: Dict[str, Any] = {}
        self._lock_handles: List[LockHandle] = []
        self._qb_opener: Optional[urllib.request.OpenerDirector] = None
        self._steps_requested: List[str] = []
        self._async_steps: Dict[str, AsyncStep] = {}
        self._transcribe_merge_pending = False
        self.error_reporter = self.spec.error_reporter
        self.recovery_manager = self.spec.recovery_manager
        self.benchmark_runner = BenchmarkRunner(
            self.recovery_manager.state if self.recovery_manager else None
        )
        self._benchmark_applied_steps: set[str] = set()
        self.network_policy = spec.network_policy or load_network_policy({})
        self._scan_language_map = self._load_scan_language_map(self.spec.scan_language_map)
        self._scan_language_filter = {
            str(lang).strip().lower()
            for lang in (self.spec.scan_languages or [])
            if str(lang).strip()
        }
        if self._scan_language_filter and not self._scan_language_map:
            raise ValueError(
                "Scan language filter requires --pipeline-scan-language-map or scan_language_map in settings."
            )
        if self.spec.benchmark_overrides:
            self.stats["benchmark_overrides"] = dict(self.spec.benchmark_overrides)
        if self.spec.recovery_overrides:
            self.stats["recovery_overrides"] = dict(self.spec.recovery_overrides)

        if self.spec.resume:
            self._load_manifest()

    # ------------------------------------------------------------------
    # Pipeline execution
    # ------------------------------------------------------------------

    def run(self) -> Dict[str, Any]:
        steps = self._resolve_steps()
        self._steps_requested = list(steps)
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        if not self.manifest_path.exists():
            if self.spec.resume:
                self.stats["resume_manifest_missing"] = True
                self._append_event(
                    {
                        "event": "resume_manifest_missing",
                        "detail": "manifest_missing_bootstrap",
                        "resume": True,
                    }
                )
            self._write_manifest(state="pending", steps_requested=steps)

        try:
            self._acquire_locks()
        except Exception as exc:
            error_detail = str(exc)
            self.stats["lock_acquire_error"] = error_detail
            self._write_pipeline_status(
                state="failed",
                status="failed",
                error=error_detail,
            )
            self._append_event(
                {
                    "event": "pipeline_error",
                    "step": "lock_acquire",
                    "step_index": 0,
                    "error": error_detail,
                }
            )
            self._write_manifest(
                state="failed",
                steps_requested=steps,
                error=error_detail,
                error_detail=error_detail,
            )
            try:
                self._write_pipeline_summary(
                    state="failed",
                    error=error_detail,
                    error_detail=error_detail,
                    failed_step="lock_acquire",
                    failed_index=0,
                )
            except Exception as summary_exc:
                self.stats.setdefault("summary_errors", []).append(str(summary_exc))
            raise
        try:
            if not self.spec.curator_root.exists():
                if self.spec.lite_mode:
                    self.stats["curator_missing"] = str(self.spec.curator_root)
                else:
                    raise FileNotFoundError(f"Missing curator root: {self.spec.curator_root}")

            self._write_manifest(state="running", steps_requested=steps)
            self._write_pipeline_status(state="running")
            self._build_auto_denylist()
            if self.spec.resume:
                self._append_event(
                    {
                        "event": "pipeline_resume",
                        "steps_run": list(self.steps_run),
                        "steps_skipped": list(self.steps_skipped),
                        "resume": True,
                    }
                )
            self._append_event(
                {
                    "event": "pipeline_start",
                    "task": self.spec.task,
                    "steps": steps,
                    "step_count": len(steps),
                    "resume": self.spec.resume,
                }
            )

            try:
                current_step: Optional[str] = None
                current_index: Optional[int] = None
                retry_policy = self._resolve_retry_policy()
                parallel_transcribe: Optional[bool] = None
                for index, step in enumerate(steps, start=1):
                    current_step = step
                    current_index = index
                    if step in {
                        "chunk",
                        "dedup",
                        "teach",
                        "init_db",
                        "ingest_units",
                        "export_ready",
                        "quality",
                        "evaluate",
                        "wrap",
                        "train",
                    }:
                        if "transcribe" in self._async_steps:
                            self._wait_async_step("transcribe")
                        if self._merge_transcriptions_if_needed():
                            self._transcribe_merge_pending = False
                    if self._consume_skip_request(step):
                        self.steps_skipped.append(step)
                        self._record_step_status(step, index, status="skipped", detail="manual_skip")
                        self._append_event(
                            {
                                "event": "step_skip",
                                "step": step,
                                "step_index": index,
                                "skip_reason": "manual_skip",
                            }
                        )
                        self._checkpoint_manifest(state="running")
                        self._write_pipeline_status(
                            state="running",
                            current_step=step,
                            current_index=index,
                            status="skipped",
                        )
                        continue
                    skip_reason = self._skip_reason(step)
                    if skip_reason:
                        self.steps_skipped.append(step)
                        self._record_step_status(step, index, status="skipped", detail=skip_reason)
                        self._append_event(
                            {
                                "event": "step_skip",
                                "step": step,
                                "step_index": index,
                                "skip_reason": skip_reason,
                            }
                        )
                        self._checkpoint_manifest(state="running")
                        self._write_pipeline_status(
                            state="running",
                            current_step=step,
                            current_index=index,
                            status="skipped",
                        )
                        continue
                    handler = self._step_handlers().get(step)
                    if handler is None:
                        raise ValueError(f"Unknown pipeline step: {step}")
                    applied, reasons = self._apply_benchmark_step(step)
                    if applied:
                        self._append_event(
                            {
                                "event": "benchmark_apply",
                                "step": step,
                                "overrides": applied,
                                "reasons": reasons,
                            }
                        )
                    if step == "transcribe" and parallel_transcribe is None:
                        parallel_transcribe = self._should_parallelize_transcribe(steps)
                    step_started_at = _now_iso()
                    self._append_event(
                        {
                            "event": "step_start",
                            "step": step,
                            "step_index": index,
                        }
                    )
                    if step == "transcribe" and parallel_transcribe:
                        self._record_step_status(
                            step,
                            index,
                            status="running_async",
                            started_at=step_started_at,
                            detail="progressive",
                        )
                        self._checkpoint_manifest(state="running")
                        self._write_pipeline_status(
                            state="running",
                            current_step=step,
                            current_index=index,
                            status="running_async",
                            started_at=step_started_at,
                        )
                        self._append_event(
                            {
                                "event": "step_parallel",
                                "step": step,
                                "step_index": index,
                            }
                        )
                        self._start_async_step(step, index, handler)
                        continue
                    self._record_step_status(step, index, status="running", started_at=step_started_at)
                    self._checkpoint_manifest(state="running")
                    self._write_pipeline_status(
                        state="running",
                        current_step=step,
                        current_index=index,
                        status="running",
                        started_at=step_started_at,
                    )
                    started = time.monotonic()
                    attempt = 0
                    skipped_by_request = False
                    while True:
                        try:
                            handler()
                            break
                        except SkipStep:
                            skipped_by_request = True
                            break
                        except Exception as exc:
                            attempt += 1
                            if retry_policy and step in retry_policy["steps"] and attempt <= retry_policy["max_retries"]:
                                backoff = retry_policy["backoff_seconds"] * (
                                    retry_policy["backoff_multiplier"] ** (attempt - 1)
                                )
                                self._record_step_status(
                                    step,
                                    index,
                                    status="retrying",
                                    detail=str(exc),
                                    attempts=attempt,
                                )
                                self._append_event(
                                    {
                                        "event": "step_retry",
                                        "step": step,
                                        "step_index": index,
                                        "attempt": attempt,
                                        "error": str(exc),
                                        "backoff_seconds": round(backoff, 2),
                                    }
                                )
                                self._checkpoint_manifest(state="running")
                                self._write_pipeline_status(
                                    state="running",
                                    current_step=step,
                                    current_index=index,
                                    status="retrying",
                                    started_at=step_started_at,
                                )
                                time.sleep(max(0.1, backoff))
                                continue
                            raise
                    if skipped_by_request:
                        duration = round(time.monotonic() - started, 2)
                        self.steps_skipped.append(step)
                        self._record_step_status(
                            step,
                            index,
                            status="skipped",
                            detail="manual_skip",
                            duration_seconds=duration,
                            ended_at=_now_iso(),
                            attempts=attempt,
                        )
                        self._checkpoint_manifest(state="running")
                        self._append_event(
                            {
                                "event": "step_skip",
                                "step": step,
                                "step_index": index,
                                "skip_reason": "manual_skip",
                                "duration_seconds": duration,
                            }
                        )
                        self._write_pipeline_status(
                            state="running",
                            current_step=step,
                            current_index=index,
                            status="skipped",
                        )
                        continue
                    duration = round(time.monotonic() - started, 2)
                    if step not in self.steps_run:
                        self.steps_run.append(step)
                    self._record_step_status(
                        step,
                        index,
                        status="completed",
                        duration_seconds=duration,
                        ended_at=_now_iso(),
                        attempts=attempt,
                    )
                    self._checkpoint_manifest(state="running")
                    self._append_event(
                        {
                            "event": "step_end",
                            "step": step,
                            "step_index": index,
                            "duration_seconds": duration,
                        }
                    )
                    self._write_pipeline_status(
                        state="running",
                        current_step=step,
                        current_index=index,
                        status="completed",
                    )
                    if self.recovery_manager:
                        self.recovery_manager.record_pipeline_progress(
                            run_id=self.run_id,
                            step=step,
                            index=index,
                        )
                if "transcribe" in self._async_steps:
                    self._wait_async_step("transcribe")
                if self._merge_transcriptions_if_needed():
                    self._transcribe_merge_pending = False
                self._checkpoint_manifest(state="running")
            except KeyboardInterrupt:
                error_detail = "keyboard_interrupt"
                if current_step:
                    self._record_step_status(
                        current_step,
                        current_index or 0,
                        status="interrupted",
                        detail=error_detail,
                        ended_at=_now_iso(),
                    )
                self._write_pipeline_status(
                    state="stopped",
                    current_step=current_step,
                    current_index=current_index,
                    status="interrupted",
                    error=error_detail,
                )
                self._append_event(
                    {
                        "event": "pipeline_interrupt",
                        "step": current_step,
                        "step_index": current_index,
                        "error": error_detail,
                    }
                )
                self._write_manifest(
                    state="stopped",
                    steps_requested=steps,
                    error=error_detail,
                    error_detail=error_detail,
                )
                try:
                    self._write_pipeline_summary(
                        state="stopped",
                        error=error_detail,
                        error_detail=error_detail,
                        failed_step=current_step,
                        failed_index=current_index,
                    )
                except Exception as summary_exc:
                    self.stats.setdefault("summary_errors", []).append(str(summary_exc))
                raise
            except Exception as exc:
                error_id = None
                error_detail = str(exc)
                if current_step:
                    self._record_step_status(
                        current_step,
                        current_index or 0,
                        status="failed",
                        detail=error_detail,
                        ended_at=_now_iso(),
                    )
                if self.error_reporter:
                    context = ErrorContext(
                        run_id=self.run_id,
                        mode="llm-pipeline",
                        pipeline_step=current_step,
                        pipeline_index=current_index,
                        source="data_curation_pipeline",
                    )
                    error_id = self.error_reporter.report_fatal(
                        error_detail,
                        exc=exc,
                        context=context,
                    )
                if self.recovery_manager:
                    self.recovery_manager.record_fatal(
                        error_id=error_id,
                        run_id=self.run_id,
                        step=current_step,
                        index=current_index,
                        gpu_overload=is_gpu_overload_error(error_detail),
                    )
                self._write_pipeline_status(
                    state="failed",
                    current_step=current_step,
                    current_index=current_index,
                    status="failed",
                    error=error_detail,
                    error_id=error_id,
                )
                self._append_event(
                    {
                        "event": "pipeline_error",
                        "step": current_step,
                        "step_index": current_index,
                        "error": error_detail,
                        "error_id": error_id,
                    }
                )
                self._write_manifest(
                    state="failed",
                    steps_requested=steps,
                    error=error_detail,
                    error_id=error_id,
                    error_detail=error_detail,
                )
                try:
                    self._write_pipeline_summary(
                        state="failed",
                        error=error_detail,
                        error_id=error_id,
                        error_detail=error_detail,
                        failed_step=current_step,
                        failed_index=current_index,
                    )
                except Exception as summary_exc:
                    self.stats.setdefault("summary_errors", []).append(str(summary_exc))
                raise

            dataset_version_path = self._write_dataset_version()
            self._register_trained_model(dataset_version_path)
            self._register_training_run(dataset_version_path)
            self._write_pipeline_quality_report()
            summary_path = self._write_pipeline_summary()

            artifact = Artifact(
                artifact_type="llm_pipeline_report",
                content={
                    "run_id": self.run_id,
                    "task": self.spec.task,
                    "workspace": str(self.workspace),
                    "steps": self.steps_run,
                    "steps_skipped": self.steps_skipped,
                    "outputs": self.outputs,
                    "stats": self.stats,
                },
                source="llm_pipeline",
                metadata={
                    "search_provider": self.spec.search_provider,
                    "created_at": self.created_at,
                },
            )
            artifact_path = save_artifact(artifact)
            self.outputs["artifact"] = str(artifact_path)
            if summary_path:
                self.outputs["pipeline_summary"] = str(summary_path)
            self._write_manifest(state="completed", steps_requested=steps)
            self._append_event(
                {
                    "event": "pipeline_complete",
                    "steps_run": list(self.steps_run),
                    "steps_skipped": list(self.steps_skipped),
                }
            )
            self._write_pipeline_status(state="completed")

            return {
                "run_id": self.run_id,
                "workspace": str(self.workspace),
                "artifact_path": str(artifact_path),
                "steps": self.steps_run,
            }
        finally:
            self._release_locks()

    # ------------------------------------------------------------------
    # Auto denylist
    # ------------------------------------------------------------------

    @staticmethod
    def _keyword_patterns(keywords: List[str]) -> List[str]:
        patterns: List[str] = []
        for keyword in keywords:
            keyword = keyword.strip().lower()
            if not keyword:
                continue
            patterns.append(f"*{keyword}*")
        return patterns

    def _build_auto_denylist(self) -> None:
        if not self.spec.auto_denylist:
            return
        allowlist = self.spec.allowlist_file
        if allowlist is None or not allowlist.exists():
            self.stats.setdefault("auto_denylist", {})["status"] = "allowlist_missing"
            return
        target = self.spec.auto_denylist_path or (self.workspace / "denylist_auto.txt")
        keyword_patterns = self._keyword_patterns(self.spec.fast_transcribe_deny_keywords)
        try:
            invalid = build_media_denylist(
                allowlist_file=allowlist,
                output_path=target,
                ffprobe_binary=self.spec.ffprobe_binary,
            )
        except Exception as exc:
            self.stats.setdefault("auto_denylist", {})["error"] = str(exc)
            invalid = []
        existing = []
        if target.exists():
            existing = [
                line.strip()
                for line in target.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        combined = keyword_patterns + [entry for entry in existing if entry not in keyword_patterns]
        if combined:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("\n".join(combined) + "\n", encoding="utf-8")
            self.spec.denylist_file = target
            self.stats["auto_denylist"] = {
                "path": str(target),
                "count": len(invalid),
                "keyword_patterns": len(keyword_patterns),
            }
        else:
            self.stats["auto_denylist"] = {"status": "no_invalid_files"}

    def _build_auto_denylist_from_scan(
        self,
        scan_index_path: Path,
        *,
        force: bool = False,
    ) -> Dict[str, object]:
        if not self.spec.auto_denylist or not scan_index_path.exists():
            return {}

        stats = self.stats.setdefault("auto_denylist", {})
        try:
            current_mtime = scan_index_path.stat().st_mtime
        except OSError:
            current_mtime = None
        if not force and current_mtime is not None and stats.get("scan_index_mtime") == current_mtime:
            return {}

        video_paths: List[str] = []
        seen: set[str] = set()
        with scan_index_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except Exception:
                    continue
                raw_path = entry.get("path") or ""
                if not raw_path:
                    continue
                candidate = Path(raw_path).expanduser()
                if not candidate.is_absolute():
                    candidate = (self.workspace / candidate).resolve()
                suffix = candidate.suffix.lower()
                if suffix not in VIDEO_EXTENSIONS:
                    continue
                normalized = str(candidate)
                if normalized in seen:
                    continue
                seen.add(normalized)
                video_paths.append(normalized)

        stats["scan_index_mtime"] = current_mtime
        stats["video_allowlist_count"] = len(video_paths)
        if not video_paths:
            return {"allowlist": 0}

        allowlist_path = self.workspace / "video_allowlist.txt"
        allowlist_path.parent.mkdir(parents=True, exist_ok=True)
        allowlist_path.write_text("\n".join(video_paths) + "\n", encoding="utf-8")

        denylist_path = self.workspace / "transcribe_denylist.txt"
        if denylist_path.exists():
            denylist_path.unlink()
        keyword_patterns = self._keyword_patterns(self.spec.fast_transcribe_deny_keywords)
        try:
            invalid = build_media_denylist(
                allowlist_file=allowlist_path,
                output_path=denylist_path,
                ffprobe_binary=self.spec.ffprobe_binary,
            )
        except Exception as exc:
            stats["auto_denylist_error"] = str(exc)
            invalid = []

        existing = []
        if denylist_path.exists():
            existing = [
                line.strip()
                for line in denylist_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        combined = keyword_patterns + [entry for entry in existing if entry not in keyword_patterns]
        if combined:
            denylist_path.parent.mkdir(parents=True, exist_ok=True)
            denylist_path.write_text("\n".join(combined) + "\n", encoding="utf-8")
            self.spec.denylist_file = denylist_path
            stats.update(
                {
                    "video_allowlist": str(allowlist_path),
                    "denylist_path": str(denylist_path),
                    "invalid_count": len(invalid),
                    "keyword_patterns": len(keyword_patterns),
                }
            )
        else:
            stats["status"] = "no_invalid_files"
        stats["scan_index_mtime"] = current_mtime
        return {
            "allowlist_count": len(video_paths),
            "invalid_count": len(invalid),
        }

    # ------------------------------------------------------------------
    # Step resolution and manifest
    # ------------------------------------------------------------------

    def _resolve_steps(self) -> List[str]:
        if self.spec.steps is not None:
            steps = list(self.spec.steps)
        else:
            steps = list(DEFAULT_STEP_ORDER)
            if not self.spec.manifest_enabled and "manifest" in steps:
                steps.remove("manifest")
            if not self.spec.transcribe_enabled and "transcribe" in steps:
                steps.remove("transcribe")
            if not self.spec.quality_enabled and "quality" in steps:
                steps.remove("quality")
            if not self.spec.evaluation_enabled and "evaluate" in steps:
                steps.remove("evaluate")

        if self.spec.lite_mode:
            skipped = [step for step in steps if step in EXTERNAL_STEPS]
            if skipped:
                if self.spec.steps is not None:
                    raise ValueError(
                        "Explicit pipeline steps are disabled in lite mode: "
                        + ", ".join(skipped)
                        + "; use --pipeline-full for external curation steps."
                    )
                self.stats["lite_mode_skipped"] = skipped
            steps = [step for step in steps if step not in EXTERNAL_STEPS]

        if self.spec.start_at:
            if self.spec.start_at not in steps:
                if self.spec.lite_mode and self.spec.start_at in EXTERNAL_STEPS:
                    raise ValueError(
                        f"Step '{self.spec.start_at}' is disabled in lite mode; "
                        "use --pipeline-full to run external curation steps."
                    )
                raise ValueError(f"Unknown start_at step: {self.spec.start_at}")
            steps = steps[steps.index(self.spec.start_at) :]

        if self.spec.stop_after:
            if self.spec.stop_after not in steps:
                if self.spec.lite_mode and self.spec.stop_after in EXTERNAL_STEPS:
                    raise ValueError(
                        f"Step '{self.spec.stop_after}' is disabled in lite mode; "
                        "use --pipeline-full to run external curation steps."
                    )
                raise ValueError(f"Unknown stop_after step: {self.spec.stop_after}")
            steps = steps[: steps.index(self.spec.stop_after) + 1]

        return steps

    def _should_parallelize_transcribe(self, steps: List[str]) -> bool:
        if not self.spec.progressive_enabled:
            return False
        if "transcribe" not in steps or "extract" not in steps:
            return False
        input_path = self._resolve_transcribe_input_path()
        if not input_path:
            return False
        if (self.spec.performance_preset or "balanced").strip().lower() == "max-performance":
            return True
        return self._is_large_transcribe_run(input_path)

    def _start_async_step(self, step: str, index: int, handler: Callable[[], None]) -> None:
        info = AsyncStep(step=step, index=index, thread=threading.Thread(), started_at=time.monotonic())

        def runner() -> None:
            try:
                handler()
            except Exception as exc:
                info.error = exc

        info.thread = threading.Thread(target=runner, daemon=True)
        self._async_steps[step] = info
        info.thread.start()

    def _wait_async_step(self, step: str) -> None:
        info = self._async_steps.get(step)
        if not info:
            return
        info.thread.join()
        duration = round(time.monotonic() - info.started_at, 2)
        if isinstance(info.error, SkipStep):
            self.steps_skipped.append(step)
            self._record_step_status(
                step,
                info.index,
                status="skipped",
                detail="manual_skip",
                duration_seconds=duration,
                ended_at=_now_iso(),
            )
            self._append_event(
                {
                    "event": "step_skip",
                    "step": step,
                    "step_index": info.index,
                    "skip_reason": "manual_skip",
                    "duration_seconds": duration,
                }
            )
            self._checkpoint_manifest(state="running")
            self._async_steps.pop(step, None)
            if step == "transcribe":
                self._transcribe_merge_pending = False
            return
        if info.error:
            raise info.error
        if step not in self.steps_run:
            self.steps_run.append(step)
        self._record_step_status(
            step,
            info.index,
            status="completed",
            duration_seconds=duration,
            ended_at=_now_iso(),
        )
        self._append_event(
            {
                "event": "step_end",
                "step": step,
                "step_index": info.index,
                "duration_seconds": duration,
                "detail": "async",
            }
        )
        self._async_steps.pop(step, None)

    def _effective_download_max_bytes(self) -> Optional[int]:
        try:
            max_bytes = int(self.spec.download_max_bytes)
        except (TypeError, ValueError):
            return None
        return max_bytes if max_bytes > 0 else None

    def _teach_llm_uses_gpu(self) -> bool:
        if not self.spec.teach_llm_enabled:
            return False
        if self.spec.teach_llm_provider == "transformers":
            return self.spec.teach_llm_device in {"cuda", "auto"}
        if self.spec.teach_llm_provider == "llama_cpp":
            if self.spec.teach_llm_device in {"cuda", "auto"}:
                return True
            return self.spec.teach_llm_gpu_layers > 0
        return False

    def _uses_gpu(self) -> bool:
        if self.spec.transcribe_enabled and self.spec.transcribe_device in {"cuda", "auto"}:
            return True
        return self._teach_llm_uses_gpu()

    def _uses_gpu_for_steps(self, steps: Optional[List[str]] = None) -> bool:
        active_steps = steps or self._steps_requested
        if active_steps:
            if (
                "transcribe" in active_steps
                and self.spec.transcribe_enabled
                and self.spec.transcribe_device in {"cuda", "auto"}
            ):
                return True
            if "teach" in active_steps and self._teach_llm_uses_gpu():
                return True
            return False
        return self._uses_gpu()

    def _resolve_lock_names(self) -> List[str]:
        names = [f"pipeline_{self.run_id}"]
        if self.spec.inbox_dir:
            digest = hashlib.sha1(str(self.spec.inbox_dir).encode("utf-8")).hexdigest()[:8]
            names.append(f"inbox_{digest}")
        if self._uses_gpu_for_steps(self._steps_requested):
            names.append("gpu")
        return names

    def _ensure_rust_binary(
        self,
        *,
        name: str,
        crate_dir: Path,
        binary_name: str,
    ) -> Optional[Path]:
        target = rust_engine_path(crate_dir, binary_name)
        if target.is_file() and os.access(target, os.X_OK):
            return target
        cargo = self._find_cargo()
        if not cargo or not crate_dir.exists():
            return None
        print(
            f"[Pipeline] Rust engine '{name}' binary missing; building with cargo --offline, please wait...",
            file=sys.stderr,
        )
        try:
            subprocess.run(
                [cargo, "build", "--release", "--locked", "--offline"],
                cwd=str(crate_dir),
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            return None
        return target if target.is_file() and os.access(target, os.X_OK) else None

    @staticmethod
    def _find_cargo() -> Optional[str]:
        """Find Cargo even when the Python virtualenv hides rustup's PATH."""

        discovered = shutil.which("cargo")
        if discovered:
            return discovered

        candidates: List[Path] = []
        configured_home = os.environ.get("CARGO_HOME", "").strip()
        if configured_home:
            candidates.append(Path(configured_home).expanduser() / "bin" / "cargo")
        candidates.extend(
            [
                ROOT / ".venv" / "bin" / "cargo",
                Path.home() / ".cargo" / "bin" / "cargo",
            ]
        )
        for candidate in candidates:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
        return None

    def _acquire_locks(self) -> None:
        if not self.spec.locks_enabled:
            self.stats["locks"] = {"enabled": False}
            return
        wait_seconds = self.spec.lock_wait_seconds
        if wait_seconds is not None and wait_seconds < 0:
            wait_seconds = None
        registry = LockRegistry(Path("storage") / "locks")
        names = self._resolve_lock_names()
        acquired: List[LockHandle] = []
        try:
            for name in names:
                handle = registry.acquire(
                    name,
                    timeout_seconds=wait_seconds,
                    stale_seconds=self.spec.lock_stale_seconds,
                    metadata={"run_id": self.run_id, "task": self.spec.task},
                )
                acquired.append(handle)
        except LockTimeout as exc:
            acquired_names = [handle.name for handle in acquired]
            self.stats["locks"] = {
                "enabled": True,
                "names": names,
                "wait_seconds": wait_seconds,
                "stale_seconds": self.spec.lock_stale_seconds,
                "acquired": acquired_names,
                "error": str(exc),
            }
            for handle in acquired:
                registry.release(handle)
            self._append_event(
                {
                    "event": "lock_acquire_failed",
                    "locks": names,
                    "error": str(exc),
                }
            )
            raise RuntimeError(str(exc)) from exc
        self._lock_handles = acquired
        self.stats["locks"] = {
            "enabled": True,
            "names": names,
            "wait_seconds": wait_seconds,
            "stale_seconds": self.spec.lock_stale_seconds,
        }
        self._append_event(
            {
                "event": "lock_acquire",
                "locks": names,
            }
        )

    def _release_locks(self) -> None:
        if not self._lock_handles:
            return
        registry = LockRegistry(Path("storage") / "locks")
        released = [handle.name for handle in self._lock_handles]
        for handle in self._lock_handles:
            registry.release(handle)
        self._lock_handles = []
        self.stats["locks"] = {
            "enabled": bool(self.spec.locks_enabled),
            "names": released,
            "released": True,
            "released_at": _now_iso(),
        }
        self._append_event(
            {
                "event": "lock_release",
                "locks": released,
            }
        )

    def _append_event(self, payload: Dict[str, Any]) -> None:
        event = dict(payload)
        event.setdefault("timestamp", _now_iso())
        event.setdefault("run_id", self.run_id)
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=True) + "\n")
        self._append_human_log(event)
        if self.spec.event_callback:
            try:
                self.spec.event_callback(dict(event))
            except Exception as exc:
                self.stats.setdefault("event_callback_errors", []).append(str(exc))
        if event.get("event") in {"pipeline_start", "step_start", "step_end", "step_skip", "step_retry"}:
            try:
                self._checkpoint_manifest(state="running")
            except Exception as exc:
                self.stats.setdefault("manifest_checkpoint_errors", []).append(str(exc))

    def _append_human_log(self, event: Dict[str, Any]) -> None:
        label = event.get("event")
        if not label:
            return
        lines = []
        timestamp = event.get("timestamp") or _now_iso()
        if label == "pipeline_start":
            steps = event.get("steps") or []
            resume = bool(event.get("resume"))
            lines.append(
                f"{timestamp} PIPELINE START run_id={self.run_id} steps={len(steps)} resume={resume}"
            )
        elif label == "pipeline_resume":
            steps_run = event.get("steps_run") or []
            steps_skipped = event.get("steps_skipped") or []
            lines.append(
                f"{timestamp} PIPELINE RESUME steps_run={len(steps_run)} steps_skipped={len(steps_skipped)}"
            )
        elif label == "pipeline_complete":
            steps_run = event.get("steps_run") or []
            steps_skipped = event.get("steps_skipped") or []
            lines.append(
                f"{timestamp} PIPELINE COMPLETE steps_run={len(steps_run)} steps_skipped={len(steps_skipped)}"
            )
        elif label == "pipeline_error":
            step = event.get("step") or "-"
            error = event.get("error") or "unknown"
            error_id = event.get("error_id") or "-"
            lines.append(
                f"{timestamp} PIPELINE ERROR step={step} error={error} error_id={error_id}"
            )
        elif label == "step_start":
            step = event.get("step") or "-"
            idx = event.get("step_index") or "-"
            lines.append(f"{timestamp} STEP START {step} ({idx})")
        elif label == "step_end":
            step = event.get("step") or "-"
            idx = event.get("step_index") or "-"
            duration = event.get("duration_seconds")
            suffix = f" duration={duration}s" if duration is not None else ""
            lines.append(f"{timestamp} STEP END {step} ({idx}){suffix}")
        elif label == "step_skip":
            step = event.get("step") or "-"
            idx = event.get("step_index") or "-"
            reason = event.get("skip_reason") or "unknown"
            lines.append(f"{timestamp} STEP SKIP {step} ({idx}) reason={reason}")
        elif label == "step_retry":
            step = event.get("step") or "-"
            idx = event.get("step_index") or "-"
            attempt = event.get("attempt") or "-"
            backoff = event.get("backoff_seconds")
            suffix = f" backoff={backoff}s" if backoff is not None else ""
            lines.append(f"{timestamp} STEP RETRY {step} ({idx}) attempt={attempt}{suffix}")
        elif label == "step_parallel":
            step = event.get("step") or "-"
            idx = event.get("step_index") or "-"
            lines.append(f"{timestamp} STEP PARALLEL {step} ({idx})")
        elif label == "lock_acquire":
            locks = event.get("locks") or []
            preview = ",".join(str(name) for name in locks[:5])
            suffix = f" (+{len(locks) - 5} more)" if len(locks) > 5 else ""
            detail = f" locks={preview}{suffix}" if locks else ""
            lines.append(f"{timestamp} LOCK ACQUIRE count={len(locks)}{detail}")
        elif label == "lock_acquire_failed":
            locks = event.get("locks") or []
            preview = ",".join(str(name) for name in locks[:5])
            suffix = f" (+{len(locks) - 5} more)" if len(locks) > 5 else ""
            detail = f" locks={preview}{suffix}" if locks else ""
            error = event.get("error") or "-"
            lines.append(
                f"{timestamp} LOCK ACQUIRE FAILED count={len(locks)}{detail} error={error}"
            )
        elif label == "lock_release":
            locks = event.get("locks") or []
            preview = ",".join(str(name) for name in locks[:5])
            suffix = f" (+{len(locks) - 5} more)" if len(locks) > 5 else ""
            detail = f" locks={preview}{suffix}" if locks else ""
            lines.append(f"{timestamp} LOCK RELEASE count={len(locks)}{detail}")
        if not lines:
            return
        human_log = self.workspace / "human_log.txt"
        human_log.parent.mkdir(parents=True, exist_ok=True)
        with human_log.open("a", encoding="utf-8") as handle:
            for line in lines:
                handle.write(line + "\n")
        self.outputs["human_log"] = str(human_log)

    def _resolve_retry_policy(self) -> Optional[Dict[str, Any]]:
        policy = getattr(self.error_reporter, "policy", None)
        if not policy:
            return None
        if policy.action not in {"retry", "retry_step"} or policy.max_retries <= 0:
            return None
        steps = {step for step in (policy.retry_steps or []) if str(step).strip()}
        if not steps:
            steps = {"search", "download"}
        return {
            "max_retries": int(policy.max_retries),
            "steps": steps,
            "backoff_seconds": float(policy.retry_backoff_seconds),
            "backoff_multiplier": float(policy.retry_backoff_multiplier),
        }

    def _apply_benchmark_step(self, step: str) -> Tuple[Dict[str, Any], List[str]]:
        if step in self._benchmark_applied_steps:
            return {}, []
        self._benchmark_applied_steps.add(step)
        overrides: Dict[str, Any] = {}
        reasons: List[str] = []
        raw = self.spec.benchmark_overrides or {}
        if isinstance(raw, dict):
            step_overrides: Dict[str, Any] = {}
            per_step = raw.get("per_step")
            if isinstance(per_step, dict):
                step_entry = per_step.get(step)
                if isinstance(step_entry, dict):
                    step_overrides.update(step_entry)
            step_map = raw.get("step_overrides")
            if isinstance(step_map, dict):
                step_entry = step_map.get(step)
                if isinstance(step_entry, dict):
                    step_overrides.update(step_entry)
            global_overrides = {
                key: value
                for key, value in raw.items()
                if key not in {"per_step", "step_overrides"}
            }
            overrides.update(global_overrides)
            overrides.update(step_overrides)

        recommendation = self.benchmark_runner.recommend_for_step(step, self.spec)
        if recommendation.overrides:
            overrides.update(recommendation.overrides)
            reasons.extend(recommendation.reasons)

        applied = self._apply_pipeline_overrides(overrides)
        if applied:
            self.stats.setdefault("benchmark_applied", {})[step] = applied
        return applied, reasons

    def _apply_pipeline_overrides(self, overrides: Dict[str, Any]) -> Dict[str, Any]:
        applied: Dict[str, Any] = {}
        for key, value in overrides.items():
            if key == "teach_llm_max_new_tokens":
                try:
                    self.spec.teach_llm_max_new_tokens = int(value)
                except (TypeError, ValueError):
                    continue
                applied[key] = self.spec.teach_llm_max_new_tokens
            elif key == "teach_llm_threads":
                try:
                    self.spec.teach_llm_threads = int(value)
                except (TypeError, ValueError):
                    continue
                applied[key] = self.spec.teach_llm_threads
            elif key == "transcribe_max_chars":
                try:
                    self.spec.transcribe_max_chars = int(value)
                except (TypeError, ValueError):
                    continue
                applied[key] = self.spec.transcribe_max_chars
            elif key == "teach_llm_gpu_layers":
                try:
                    self.spec.teach_llm_gpu_layers = int(value)
                except (TypeError, ValueError):
                    continue
                applied[key] = self.spec.teach_llm_gpu_layers
            elif key == "teach_llm_context_length":
                try:
                    self.spec.teach_llm_context_length = int(value)
                except (TypeError, ValueError):
                    continue
                applied[key] = self.spec.teach_llm_context_length
            elif key == "teach_llm_max_gpu_memory_gb":
                try:
                    self.spec.teach_llm_max_gpu_memory_gb = float(value)
                except (TypeError, ValueError):
                    continue
                applied[key] = self.spec.teach_llm_max_gpu_memory_gb
        return applied

    def _record_step_status(
        self,
        step: str,
        index: int,
        *,
        status: str,
        started_at: Optional[str] = None,
        ended_at: Optional[str] = None,
        duration_seconds: Optional[float] = None,
        detail: Optional[str] = None,
        attempts: Optional[int] = None,
    ) -> None:
        status_map = self.stats.setdefault("step_status", {})
        entry = dict(status_map.get(step) or {})
        entry["status"] = status
        entry["index"] = index
        if started_at:
            entry["started_at"] = started_at
        if ended_at:
            entry["ended_at"] = ended_at
        if duration_seconds is not None:
            entry["duration_seconds"] = duration_seconds
            self.stats.setdefault("step_durations", {})[step] = duration_seconds
        if attempts is not None:
            entry["attempts"] = attempts
        if detail:
            entry["detail"] = detail
        status_map[step] = entry
        self.stats["last_step"] = step
        self.stats["last_step_index"] = index

    def _checkpoint_manifest(
        self,
        *,
        state: str = "running",
        error: Optional[str] = None,
        error_id: Optional[str] = None,
        error_detail: Optional[str] = None,
    ) -> None:
        if not self._steps_requested:
            return
        self._write_manifest(
            state=state,
            steps_requested=list(self._steps_requested),
            error=error,
            error_id=error_id,
            error_detail=error_detail,
        )

    def _write_manifest(
        self,
        *,
        state: str,
        steps_requested: List[str],
        error: Optional[str] = None,
        error_id: Optional[str] = None,
        error_detail: Optional[str] = None,
    ) -> None:
        payload = {
            "run_id": self.run_id,
            "task": self.spec.task,
            "created_at": self.created_at,
            "updated_at": _now_iso(),
            "workspace": str(self.workspace),
            "steps_requested": steps_requested,
            "steps_run": self.steps_run,
            "steps_skipped": self.steps_skipped,
            "outputs": self.outputs,
            "stats": self.stats,
            "benchmark_overrides": self.spec.benchmark_overrides,
            "recovery_overrides": self.spec.recovery_overrides,
            "search_terms": self.spec.search_terms,
            "sources": self.spec.sources,
            "state": state,
            "resume": self.spec.resume,
        }
        if error:
            payload["error"] = error
        if error_id:
            payload["error_id"] = error_id
        if error_detail and error_detail != error:
            payload["error_detail"] = error_detail

        with self.manifest_path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    def _write_pipeline_status(
        self,
        *,
        state: str,
        current_step: Optional[str] = None,
        current_index: Optional[int] = None,
        status: Optional[str] = None,
        started_at: Optional[str] = None,
        error: Optional[str] = None,
        error_id: Optional[str] = None,
    ) -> None:
        payload: Dict[str, Any] = {
            "run_id": self.run_id,
            "task": self.spec.task,
            "workspace": str(self.workspace),
            "state": state,
            "updated_at": _now_iso(),
            "steps_run": list(self.steps_run),
            "steps_skipped": list(self.steps_skipped),
            "last_step": self.stats.get("last_step"),
            "last_step_index": self.stats.get("last_step_index"),
            "resume_requested": bool(self.spec.resume),
            "locks": self.stats.get("locks"),
        }
        if self._steps_requested:
            payload["steps_requested"] = list(self._steps_requested)
        if self._async_steps:
            payload["parallel_steps"] = sorted(self._async_steps.keys())
        if current_step:
            payload["current_step"] = current_step
        if current_index is not None:
            payload["current_step_index"] = current_index
        if status:
            payload["current_step_status"] = status
        if started_at:
            payload["current_step_started_at"] = started_at
        if error:
            payload["error"] = error
        if error_id:
            payload["error_id"] = error_id
        counts = self._status_counts()
        if counts:
            payload["counts"] = counts
        status_path = self.workspace / "pipeline_status.json"
        status_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _status_counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}

        def store(key: str, value: Optional[object]) -> None:
            if value is None:
                return
            try:
                counts[key] = int(value)
            except (TypeError, ValueError):
                return

        scan = self.stats.get("scan")
        if isinstance(scan, dict):
            store("scan_files", scan.get("files"))
        manifest = self.stats.get("manifest")
        if isinstance(manifest, dict):
            store("manifest_files", manifest.get("files"))
        build = self.stats.get("build")
        if isinstance(build, dict):
            store("build_records", build.get("records"))
        extract = self.stats.get("extract")
        if isinstance(extract, dict):
            store("extract_records", extract.get("records"))
        transcribe = self.stats.get("transcribe")
        if isinstance(transcribe, dict):
            store("transcribed_records", transcribe.get("records"))
        teach = self.stats.get("teach")
        if isinstance(teach, dict):
            store("teach_records", teach.get("records"))
        teach_quality = self.stats.get("teach_quality")
        if isinstance(teach_quality, dict):
            store("teach_quality_kept", teach_quality.get("kept"))
        export_ready = self.stats.get("export_ready")
        if isinstance(export_ready, dict):
            store("training_ready_records", export_ready.get("records"))
        quality = self.stats.get("quality")
        if isinstance(quality, dict):
            store("quality_filtered_records", quality.get("records"))
        return counts

    def _skip_request_path(self) -> Path:
        return self.workspace / "pipeline_skip.json"

    def _consume_skip_request(self, step: str) -> bool:
        path = self._skip_request_path()
        if not path.exists():
            return False
        target = ""
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                target = str(payload.get("step") or payload.get("target") or payload.get("skip") or "")
        except Exception:
            try:
                target = path.read_text(encoding="utf-8").strip()
            except Exception:
                target = ""
        target = (target or "current").strip().lower()
        step_norm = step.lower()
        if target in {"current", "all", "*"} or target == step_norm:
            try:
                path.unlink()
            except Exception:
                pass
            return True
        return False

    def _raise_if_skip_requested(self, step: str) -> None:
        if self._consume_skip_request(step):
            raise SkipStep(step)

    @staticmethod
    def _terminate_process(proc: subprocess.Popen, step: str) -> None:
        try:
            proc.send_signal(signal.SIGINT)
            proc.wait(timeout=5)
            return
        except Exception:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=3)
            return
        except Exception:
            pass
        try:
            proc.kill()
        except Exception:
            pass

    def _write_pipeline_summary(
        self,
        *,
        state: str = "completed",
        error: Optional[str] = None,
        error_id: Optional[str] = None,
        error_detail: Optional[str] = None,
        failed_step: Optional[str] = None,
        failed_index: Optional[int] = None,
    ) -> Optional[Path]:
        def parse_iso(ts: Optional[str]) -> Optional[datetime]:
            if not ts:
                return None
            value = ts.strip()
            if value.endswith("Z"):
                value = value[:-1] + "+00:00"
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                return None

        def build_step_durations(step_status: Dict[str, Any]) -> Dict[str, float]:
            durations: Dict[str, float] = {}
            for step, payload in step_status.items():
                if not isinstance(payload, dict):
                    continue
                started = parse_iso(payload.get("started_at"))
                ended = parse_iso(payload.get("ended_at"))
                if started and ended:
                    durations[step] = max(0.0, (ended - started).total_seconds())
            return durations

        def build_step_snapshot(step_status: Dict[str, Any]) -> Dict[str, Dict[str, Optional[str]]]:
            snapshot: Dict[str, Dict[str, Optional[str]]] = {}
            for step, payload in step_status.items():
                if not isinstance(payload, dict):
                    continue
                snapshot[step] = {
                    "status": payload.get("status"),
                    "started_at": payload.get("started_at"),
                    "ended_at": payload.get("ended_at"),
                }
            return snapshot

        def record(path: Path) -> Dict[str, Any]:
            return {
                "path": str(path),
                "records": self._count_jsonl(path) if path.exists() else 0,
            }

        transcribed_path = self._transcribed_output_file()
        if self._transcribed_output_dir().exists() and not transcribed_path.exists():
            transcribed_path = self._transcribed_output_dir()
        output_transcribed = self.outputs.get("transcribed_text")
        if output_transcribed:
            output_path = Path(output_transcribed)
            if output_path.exists():
                transcribed_path = output_path

        summary = {
            "run_id": self.run_id,
            "task": self.spec.task,
            "workspace": str(self.workspace),
            "state": state,
            "steps_requested": list(self._steps_requested),
            "steps_run": list(self.steps_run),
            "steps_skipped": list(self.steps_skipped),
            "last_step": self.stats.get("last_step"),
            "last_step_index": self.stats.get("last_step_index"),
            "resume": {
                "requested": bool(self.spec.resume),
                "auto": bool(self.stats.get("resume_auto")),
            },
            "outputs": dict(self.outputs),
            "stats": dict(self.stats),
            "step_status_snapshot": build_step_snapshot(self.stats.get("step_status", {}) or {}),
            "step_durations_seconds": build_step_durations(self.stats.get("step_status", {}) or {}),
            "counts": {
                "transcribed_text": record(transcribed_path),
                "teaching_units": record(self.workspace / "teaching_units.jsonl"),
                "teaching_units_refined": record(self.workspace / "teaching_units_refined.jsonl"),
                "teaching_units_quality": record(self.workspace / "teaching_units_quality.jsonl"),
                "training_ready_units": record(self.workspace / "training_ready_units.jsonl"),
                "quality_filtered": record(self.workspace / "quality_filtered.jsonl"),
            },
        }
        summary["quality_gate"] = self._summarize_quality_report(self.outputs.get("quality_report"))
        summary["coverage"] = self._summarize_pipeline_quality(self.outputs.get("pipeline_quality_report"))
        summary["evaluation"] = self._summarize_eval_report(self.outputs.get("eval_report"))
        summary["dataset_lineage"] = self._dataset_lineage_payload()
        if failed_step:
            summary["failed_step"] = failed_step
        if failed_index is not None:
            summary["failed_step_index"] = failed_index
        if error:
            summary["error"] = error
        if error_id:
            summary["error_id"] = error_id
        if error_detail and error_detail != error:
            summary["error_detail"] = error_detail
        summary_path = self.workspace / "pipeline_summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        self._write_session_state(state=state)
        return summary_path

    def _write_session_state(self, *, state: str) -> Optional[Path]:
        payload = {
            "run_id": self.run_id,
            "state": state,
            "steps_requested": list(self._steps_requested),
            "steps_run": list(self.steps_run),
            "steps_skipped": list(self.steps_skipped),
            "last_step": self.stats.get("last_step"),
            "last_step_index": self.stats.get("last_step_index"),
            "resume": {
                "requested": bool(self.spec.resume),
                "auto": bool(self.stats.get("resume_auto")),
            },
            "current_step_status": self.stats.get("step_status", {}),
        }
        state_path = self.workspace / "session_state.json"
        state_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self.outputs["session_state"] = str(state_path)
        return state_path

    def _load_manifest(self) -> None:
        if not self.manifest_path.exists():
            return
        try:
            payload = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except Exception:
            return

        self.created_at = payload.get("created_at", self.created_at)
        self.outputs = payload.get("outputs", {}) or {}
        self.stats = payload.get("stats", {}) or {}
        self.steps_run = payload.get("steps_run", []) or []
        self.steps_skipped = payload.get("steps_skipped", []) or []

    def _step_handlers(self) -> Dict[str, Any]:
        return {
            "search": self.step_search,
            "download": self.step_download,
            "scan": self.step_scan,
            "manifest": self.step_manifest,
            "classify": self.step_classify,
            "verify": self.step_verify,
            "build": self.step_build,
            "transcribe": self.step_transcribe,
            "extract": self.step_extract,
            "chunk": self.step_chunk,
            "dedup": self.step_dedup,
            "teach": self.step_teach,
            "init_db": self.step_init_db,
            "ingest_units": self.step_ingest_units,
            "export_ready": self.step_export_ready,
            "quality": self.step_quality,
            "evaluate": self.step_evaluate,
            "wrap": self.step_wrap,
            "train": self.step_train,
        }

    # ------------------------------------------------------------------
    # Steps
    # ------------------------------------------------------------------

    def step_search(self) -> None:
        provider = self.spec.search_provider.lower()
        if provider in {"none", ""}:
            return
        if not self.spec.search_terms:
            raise ValueError("Search terms are required for search step.")

        if provider == "searxng":
            if not self.spec.searx_url:
                raise ValueError("Missing --searx-url for search provider searxng.")
            results = self._search_searxng(self.spec.searx_url, self.spec.search_terms)
        elif provider in {"duckduckgo", "openweb"}:
            results = self._search_open_web(self.spec.search_terms)
        elif provider == "qbittorrent":
            if not self.spec.allow_torrents:
                raise ValueError("Torrent search requires --pipeline-allow-torrents.")
            results = self._search_qbittorrent(self.spec.search_terms)
        elif provider in {"qbittorrent-cli", "qbittorrent_cli", "qb-cli", "qbt"}:
            if not self.spec.allow_torrents:
                raise ValueError("Torrent search requires --pipeline-allow-torrents.")
            results = self._search_qbittorrent_cli(self.spec.search_terms)
        elif provider == "archie":
            results = self._search_archie(self.spec.search_terms)
        elif provider in {"ftp-auto", "ftp_auto", "ftp-discover", "ftp_discover"}:
            results = self._search_ftp_auto(self.spec.search_terms)
        elif provider == "ftp":
            results = self._search_ftp(self.spec.search_terms)
        elif provider == "veronica":
            results = self._search_veronica(self.spec.search_terms)
        elif provider == "gopher":
            results = self._search_gopher(self.spec.search_terms)
        else:
            raise ValueError(f"Unsupported search provider: {provider}")

        results, score_summary = self._apply_search_score_policy(results)

        out_path = self.workspace / "search_results.json"
        with out_path.open("w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=2)

        self.outputs["search_results"] = str(out_path)
        self.stats["search"] = {"provider": provider, "results": len(results)}
        if provider in {"duckduckgo", "openweb"}:
            self.stats["search"]["engine"] = "duckduckgo"
        if score_summary:
            self.stats["search_score"] = score_summary

    def _normalize_search_score_mode(self, raw: Optional[str]) -> str:
        mode = str(raw or "").strip().lower()
        if not mode or mode == "default":
            return "rank"
        if mode in {"none", "off", "disable", "disabled"}:
            return "off"
        if mode == "auto":
            return "auto"
        mapping = {
            "rank": "rank",
            "filter": "rank+filter",
            "topk": "rank+topk",
            "rank+filter": "rank+filter",
            "rank+topk": "rank+topk",
            "rank+filter+topk": "rank+filter+topk",
            "filter+topk": "rank+filter+topk",
            "topk+filter": "rank+filter+topk",
        }
        return mapping.get(mode, "rank")

    def _recommend_search_score_mode(self, total_results: int) -> Tuple[str, str]:
        if total_results <= 0:
            return "rank", "no_results"
        if not self.spec.download_search_results and not self.spec.download_enabled:
            return "rank", "download_disabled"
        if total_results <= 20:
            return "rank", "small_result_set"
        max_bytes = self._effective_download_max_bytes()
        if max_bytes and max_bytes < 20 * 1024 * 1024:
            return "rank+topk", "download_cap"
        if self.spec.lite_mode:
            return "rank+topk", "lite_mode"
        if self.spec.quality_enabled:
            return "rank+filter", "quality_gate"
        return "rank+topk", "large_result_set"

    def _apply_search_score_policy(
        self, results: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        requested = self._normalize_search_score_mode(self.spec.search_score_mode)
        summary: Dict[str, Any] = {
            "requested": requested,
            "total": len(results),
            "kept": len(results),
        }
        if not self.spec.search_score_enabled or requested == "off":
            summary["mode"] = "off"
            summary["reason"] = "disabled" if not self.spec.search_score_enabled else "mode_off"
            return results, summary

        scored = self._score_search_results(results)
        total = len(scored)
        effective = requested
        auto_reason: Optional[str] = None
        if requested == "auto":
            effective, auto_reason = self._recommend_search_score_mode(total)
        summary = {
            "requested": requested,
            "mode": effective,
            "total": total,
        }

        try:
            min_score = float(self.spec.search_score_min)
        except (TypeError, ValueError):
            min_score = 0.0
        try:
            top_k = int(self.spec.search_score_top_k)
        except (TypeError, ValueError):
            top_k = 0

        kept = scored
        if "filter" in effective:
            kept = [item for item in kept if item.get("score", 0.0) >= min_score]
            summary["min_score"] = min_score
        if "topk" in effective and top_k > 0:
            kept = kept[:top_k]
            summary["top_k"] = top_k
        summary["kept"] = len(kept)
        if auto_reason:
            summary["auto_reason"] = auto_reason
        return kept, summary

    def _score_search_results(self, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        terms = [term.lower() for term in self.spec.search_terms if term]
        boost_terms = {"tutorial", "guide", "documentation", "paper", "arxiv", "dataset"}
        penalty_terms = {"crack", "warez", "pirate"}
        for item in results:
            title = str(item.get("title") or "")
            summary = str(item.get("summary") or "")
            url = str(item.get("url") or "")
            hay = " ".join([title, summary, url]).lower()
            score = 0.0
            hits = []
            for term in terms:
                if term and term in hay:
                    score += 1.0
                    hits.append(term)
            if any(token in hay for token in boost_terms):
                score += 0.5
            if url.lower().endswith((".pdf", ".epub", ".md")):
                score += 0.5
            if any(token in hay for token in penalty_terms):
                score -= 1.0
            item["score"] = round(score, 2)
            item["score_hits"] = hits
        return sorted(results, key=lambda entry: entry.get("score", 0.0), reverse=True)

    def step_download(self) -> None:
        download_items: List[Dict[str, Any]] = []
        download_dir = self.downloads_dir

        for raw in self.spec.sources:
            source = raw.strip()
            if not source:
                continue
            if self._is_magnet(source) or self._is_http_url(source) or self._is_ftp_url(source):
                download_items.append({"source": source, "origin": "source"})

        if self.spec.download_search_results and "search_results" in self.outputs:
            try:
                payload = json.loads(Path(self.outputs["search_results"]).read_text())
            except Exception:
                payload = []
            for item in payload:
                url = item.get("url")
                if url and (self._is_http_url(url) or self._is_ftp_url(url) or self._is_magnet(url)):
                    download_items.append({"source": url, "origin": "search"})

        manifest = {"downloads": []}
        if not download_items:
            self.outputs["download_manifest"] = str(self.workspace / "download_manifest.json")
            self.stats["download"] = {
                "queued": 0,
                "downloaded": 0,
                "backend": self.spec.download_backend,
            }
            self._write_download_manifest(manifest)
            return

        if not self.spec.download_enabled:
            for item in download_items:
                manifest["downloads"].append(
                    {
                        "source": item["source"],
                        "origin": item["origin"],
                        "status": "skipped",
                        "reason": "download_disabled",
                    }
                )
            self._write_download_manifest(manifest)
            self.stats["download"] = {
                "queued": len(download_items),
                "downloaded": 0,
                "backend": self.spec.download_backend,
            }
            return

        download_dir.mkdir(parents=True, exist_ok=True)
        downloaded = 0
        cache_hits = 0
        cache_writes = 0
        for item in download_items:
            self._raise_if_skip_requested("download")
            source = item["source"]
            if self._is_http_url(source):
                result = self._download_http(source, download_dir)
            elif self._is_ftp_url(source):
                result = self._download_ftp(source, download_dir)
            elif self._is_magnet(source):
                result = self._enqueue_torrent(source, download_dir)
            else:
                result = {"source": source, "status": "skipped", "reason": "unsupported_scheme"}

            if result.get("status") == "downloaded":
                downloaded += 1
            if result.get("cache_hit"):
                cache_hits += 1
            if result.get("cache_write"):
                cache_writes += 1

            result["origin"] = item["origin"]
            manifest["downloads"].append(result)

        self._write_download_manifest(manifest)
        self.stats["download"] = {
            "queued": len(download_items),
            "downloaded": downloaded,
            "backend": self.spec.download_backend,
        }
        if cache_hits or cache_writes:
            self.stats["download_cache"] = {
                "mode": self.spec.download_cache_mode,
                "hits": cache_hits,
                "writes": cache_writes,
            }

    def step_scan(self) -> None:
        scan_roots: List[Path] = []
        inbox_dir = self._resolve_inbox_dir()
        if inbox_dir and self.spec.inbox_only:
            scan_roots.append(inbox_dir)
        else:
            for raw in self.spec.sources:
                path = Path(raw)
                if path.exists():
                    scan_roots.append(path)

            if self.downloads_dir.exists() and any(self.downloads_dir.iterdir()):
                scan_roots.append(self.downloads_dir)

            if self.spec.qb_download_dir and self.spec.qb_download_dir.exists():
                scan_roots.append(self.spec.qb_download_dir)

            if inbox_dir:
                scan_roots.append(inbox_dir)

        if not scan_roots:
            raise ValueError("No scan roots available. Provide --pipeline-source or downloads.")

        out_path = self.workspace / "scan_index.jsonl"
        filter_enabled = self._has_scan_filters() or self.spec.auto_denylist
        raw_path = self.workspace / "scan_index_raw.jsonl" if filter_enabled else out_path

        count = self._write_scan_index(scan_roots, raw_path)
        kept = count
        if filter_enabled:
            report = self._filter_scan_index(raw_path, out_path)
            kept = report["kept"]
            self.outputs["scan_index_raw"] = str(raw_path)
            self.outputs["scan_filter_report"] = str(report["report_path"])
            self.stats["scan_filter"] = report
            self._build_auto_denylist_from_scan(out_path, force=True)
        else:
            self._build_auto_denylist_from_scan(raw_path, force=True)

        self.outputs["scan_index"] = str(out_path)
        self.stats["scan"] = {"roots": [str(p) for p in scan_roots], "files": kept}

    def step_manifest(self) -> None:
        scan_path = self.workspace / "scan_index.jsonl"
        if not scan_path.exists():
            raise FileNotFoundError("Missing scan_index.jsonl for manifest generation.")

        manifest = self._build_dataset_manifest(scan_path)
        out_path = self.workspace / "dataset_manifest.json"
        with out_path.open("w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)

        self.outputs["dataset_manifest"] = str(out_path)
        self.stats["manifest"] = {
            "files": manifest.get("file_count"),
            "total_bytes": manifest.get("total_bytes"),
        }

    def step_classify(self) -> None:
        self._run_script(self._script_path("classify_llm.py"), step_name="classify")
        self.outputs["classified"] = str(self.workspace / "classified.jsonl")

    def step_verify(self) -> None:
        src = self.workspace / "classified.jsonl"
        dest = self.workspace / "classified_verified.jsonl"

        if self.spec.auto_verify:
            if not src.exists():
                raise FileNotFoundError("Missing classified.jsonl for auto-verify.")
            shutil.copyfile(src, dest)
            self.outputs["classified_verified"] = str(dest)
            return

        if not dest.exists():
            raise FileNotFoundError(
                "Missing classified_verified.jsonl. Review classified.jsonl or use --pipeline-auto-verify."
            )
        self.outputs["classified_verified"] = str(dest)

    def step_build(self) -> None:
        self._run_script(self._script_path("build_training_set.py"), step_name="build")
        output_path = self.workspace / "train_candidates.jsonl"
        self.outputs["train_candidates"] = str(output_path)
        self._write_build_marker(output=output_path)
        if output_path.exists():
            self.stats["build"] = {"records": self._count_jsonl(output_path)}
        else:
            self.stats["build"] = {"records": 0}

    def step_extract(self) -> None:
        script = self._script_path("extract_content.py")
        input_path = self.workspace / "train_candidates.jsonl"
        output_path = self._extracted_output_file()
        output_mode = self._resolve_jsonl_output_mode(input_path)
        args = ["--input", str(input_path), "--output", str(output_path)]
        error_report = self.workspace / "extract_errors.jsonl"
        args.extend(["--error-report", str(error_report)])
        self.outputs["extract_errors"] = str(error_report)
        if self.spec.transcribe_ocr_lang:
            args.extend(["--ocr-lang", self.spec.transcribe_ocr_lang])
        if output_mode == "per-file":
            output_dir = self._extracted_output_dir()
            args.extend(["--output-mode", "per-file", "--output-dir", str(output_dir)])
            self.outputs["extracted_text"] = str(output_dir)
        else:
            self.outputs["extracted_text"] = str(output_path)
        self._run_script(script, extra_args=args, step_name="extract")
        self._update_extract_stats(output_path)
        extract_stats = self.stats.get("extract") or {}
        failures = int(extract_stats.get("failures") or 0)
        if failures:
            report_path = self.outputs.get("extract_errors", str(error_report))
            raise RuntimeError(
                f"Content extraction failed for {failures} source diagnostic(s); "
                f"see {report_path}"
            )
        if output_mode == "per-file":
            self._merge_jsonl_dir(self._extracted_output_dir(), "extracted_text.jsonl")
        mirror_source = (
            self._extracted_output_dir() if output_mode == "per-file" else self._extracted_output_file()
        )
        if mirror_source.exists():
            self._mirror_parquet(mirror_source, "extracted_text")
        transcribe_marker = self._read_transcribe_marker()
        transcribe_merged = False
        if "transcribe" in self._async_steps:
            self._transcribe_merge_pending = True
        else:
            transcribe_merged = self._merge_transcriptions()
        output_target = (
            self._extracted_output_dir() if output_mode == "per-file" else self._extracted_output_file()
        )
        self._write_extract_marker(
            output_mode=output_mode,
            output=output_target,
            transcribe_merged=transcribe_merged,
            transcribe_marker=transcribe_marker,
        )
        self._update_extract_stats(output_target)

    def step_chunk(self) -> None:
        script = self._script_path("clean_and_chunk.py")
        candidate = self.outputs.get("extracted_text")
        if candidate:
            input_path = Path(candidate)
        else:
            input_path = self._extracted_output_file()
        output_path = self._train_chunks_output_file()
        output_mode = self._resolve_jsonl_output_mode(input_path)
        args = ["--input", str(input_path), "--output", str(output_path)]
        if output_mode == "per-file":
            output_dir = self._train_chunks_output_dir()
            args.extend(["--output-mode", "per-file", "--output-dir", str(output_dir)])
            self.outputs["train_chunks"] = str(output_dir)
        else:
            self.outputs["train_chunks"] = str(output_path)
        if self.spec.code_max_lines is not None:
            args.extend(["--code-max-lines", str(self.spec.code_max_lines)])
        if self.spec.code_overlap_lines is not None:
            args.extend(["--code-overlap-lines", str(self.spec.code_overlap_lines)])
        engine = (self.spec.chunk_engine or "rust").strip().lower()
        bin_path = self.spec.chunk_engine_bin
        if engine == "rust" and not bin_path:
            crate_dir = ROOT / "rust_tools" / "chappie_chunk_engine"
            bin_path = self._ensure_rust_binary(
                name="chunk",
                crate_dir=crate_dir,
                binary_name="chappie_chunk_engine",
            )
        if engine == "rust":
            # The Rust engine has a deterministic whitespace fallback and is
            # therefore still the correct default when no tokenizer.json is
            # installed.  Only a missing executable justifies the recorded
            # Python fallback; otherwise a fresh base install would silently
            # require the optional Transformers dependency.
            if bin_path is None or not Path(bin_path).exists():
                self.stats.setdefault("chunk_engine_fallback", []).append("binary_missing")
                print(
                    "[Pipeline] Rust chunk engine unavailable (binary missing); "
                    "using Python fallback. Set --pipeline-chunk-engine python to choose it explicitly.",
                    file=sys.stderr,
                )
                engine = "python"
        args.extend(["--engine", engine])
        if engine == "rust" and bin_path:
            args.extend(["--engine-bin", str(bin_path)])
        env = None
        if engine == "rust" and self.spec.chunk_tokenizer_json:
            env = os.environ.copy()
            env["CHAPPIE_TOKENIZER_JSON"] = str(self.spec.chunk_tokenizer_json)
        self._run_script(script, extra_args=args, step_name="chunk", env=env)
        mirror_source = (
            self._train_chunks_output_dir() if output_mode == "per-file" else self._train_chunks_output_file()
        )
        if mirror_source.exists():
            self._mirror_parquet(mirror_source, "train_chunks")
        output_target = (
            self._train_chunks_output_dir() if output_mode == "per-file" else self._train_chunks_output_file()
        )
        self._write_chunk_marker(output_mode=output_mode, output=output_target)

    def step_dedup(self) -> None:
        script = self._script_path("deduplicate_chunks.py")
        chunks_path = Path(self.outputs.get("train_chunks", str(self._train_chunks_output_file())))
        if not chunks_path.exists():
            chunks_path = self._train_chunks_output_file()
        output_path = self._train_chunks_dedup_output_file()
        output_mode = self._resolve_jsonl_output_mode(chunks_path)
        args = ["--input", str(chunks_path), "--output", str(output_path)]
        if output_mode == "per-file":
            output_dir = self._train_chunks_dedup_output_dir()
            args.extend(["--output-mode", "per-file", "--output-dir", str(output_dir)])
            self.outputs["train_chunks_dedup"] = str(output_dir)
        else:
            self.outputs["train_chunks_dedup"] = str(output_path)
        engine = (self.spec.dedup_engine or "rust").strip().lower()
        bin_path = self.spec.dedup_engine_bin
        if engine == "rust" and not bin_path:
            crate_dir = ROOT / "rust_tools" / "chappie_dedup_engine"
            bin_path = self._ensure_rust_binary(
                name="dedup",
                crate_dir=crate_dir,
                binary_name="chappie_dedup_engine",
            )
        if engine == "rust" and (bin_path is None or not Path(bin_path).exists()):
            self.stats.setdefault("dedup_engine_fallback", []).append("binary_missing")
            print(
                "[Pipeline] Rust dedup engine unavailable (binary missing); "
                "using Python fallback. Set --pipeline-dedup-engine python to choose it explicitly.",
                file=sys.stderr,
            )
            engine = "python"
        args.extend(["--engine", engine])
        if engine == "rust" and bin_path:
            args.extend(["--engine-bin", str(bin_path)])
        self._run_script(script, extra_args=args, step_name="dedup")
        mirror_source = (
            self._train_chunks_dedup_output_dir()
            if output_mode == "per-file"
            else self._train_chunks_dedup_output_file()
        )
        if mirror_source.exists():
            self._mirror_parquet(mirror_source, "train_chunks_dedup")
        output_target = (
            self._train_chunks_dedup_output_dir()
            if output_mode == "per-file"
            else self._train_chunks_dedup_output_file()
        )
        self._write_dedup_marker(output_mode=output_mode, output=output_target)

    def step_teach(self) -> None:
        output_path = self.workspace / "teaching_units.jsonl"
        external_script = self.spec.curator_root / "teaching_unit_extractor.py"
        if (
            external_script.exists()
            and not self.spec.lite_mode
            and self.spec.external_teach_extractor
        ):
            self.stats.setdefault("teach_backend", "legacy_ollama_archive")
            # Full curation must consume the result of the configured chunk /
            # dedup engines.  The historical extractor used hard-coded
            # extracted_text.jsonl and silently bypassed Rust deduplication.
            teaching_input = self.outputs.get("train_chunks_dedup")
            if teaching_input:
                teaching_input_path = Path(teaching_input)
            else:
                teaching_input_path = self._train_chunks_dedup_output_file()
            if not teaching_input_path.exists():
                teaching_input = self.outputs.get("extracted_text")
                teaching_input_path = (
                    Path(teaching_input) if teaching_input else self._extracted_output_file()
                )
            if not teaching_input_path.exists():
                raise FileNotFoundError(
                    "Missing teaching input: expected deduplicated chunks or extracted text."
                )
            self._run_script(
                external_script,
                extra_args=[
                    "--input",
                    str(teaching_input_path),
                    "--output",
                    str(output_path),
                ],
                step_name="teach",
            )
            self.outputs["teaching_input"] = str(teaching_input_path)
            self.outputs["teaching_units"] = str(output_path)
        else:
            self.stats.setdefault("teach_backend", "deterministic_builder")
            builder = ROOT / "scripts" / "build_teaching_units.py"
            if not builder.exists():
                raise FileNotFoundError(f"Missing teaching unit builder: {builder}")

            extracted_inputs = [
                path
                for path in self._resolve_extracted_inputs()
                if path.exists() and self._count_jsonl(path) > 0
            ]
            transcribed_inputs = [
                path
                for path in self._resolve_transcribed_inputs()
                if path.exists() and self._count_jsonl(path) > 0
            ]

            # ``extract`` is the canonical teaching input.  Synchronous and
            # resumed runs merge transcription records into that output before
            # reaching this step.  Feeding the raw transcript a second time
            # creates duplicate windows and, when OCR/transcription differs,
            # conflicting records with the same stable unit id.  Use the raw
            # transcript only when no extracted output exists at all.
            if extracted_inputs:
                input_jsonls = extracted_inputs
                if transcribed_inputs:
                    self.stats["teach_input_selection"] = {
                        "mode": "extracted_canonical",
                        "extracted_inputs": [str(path) for path in extracted_inputs],
                        "transcribed_inputs_ignored": [
                            str(path) for path in transcribed_inputs
                        ],
                        "reason": "transcriptions_are_merged_into_extract_output",
                    }
            else:
                input_jsonls = transcribed_inputs
                if input_jsonls:
                    self.stats["teach_input_selection"] = {
                        "mode": "transcribed_fallback",
                        "transcribed_inputs": [str(path) for path in input_jsonls],
                    }

            scan_index = self.workspace / "scan_index.jsonl"
            if not input_jsonls and not scan_index.exists():
                raise FileNotFoundError("No input for teaching units (missing scan_index.jsonl).")

            tmp_outputs: List[Path] = []
            # The scan index is the fallback when neither extraction path
            # produced records.  Combining it with extracted JSONL would
            # process the same source twice through different extraction
            # boundaries and produce unstable/duplicate teaching units.
            if not input_jsonls and scan_index.exists():
                scan_output = self.workspace / "teaching_units_scan.jsonl"
                self._run_script(
                    builder,
                    extra_args=[
                        "--output",
                        str(scan_output),
                        "--scan-index",
                        str(scan_index),
                    ],
                    cwd=self.workspace,
                    step_name="teach",
                )
                if scan_output.exists():
                    tmp_outputs.append(scan_output)

            for idx, input_jsonl in enumerate(input_jsonls, start=1):
                self._raise_if_skip_requested("teach")
                input_output = self.workspace / f"teaching_units_input_{idx}.jsonl"
                self._run_script(
                    builder,
                    extra_args=[
                        "--output",
                        str(input_output),
                        "--input-jsonl",
                        str(input_jsonl),
                    ],
                    cwd=self.workspace,
                    step_name="teach",
                )
                if input_output.exists():
                    tmp_outputs.append(input_output)

            if tmp_outputs:
                merge_stats = self._merge_teaching_unit_outputs(tmp_outputs, output_path)
                self.outputs["teaching_units"] = str(output_path)
                self.stats["teach"] = merge_stats

            if not output_path.exists():
                self.stats["teach"] = {"records": 0}

        if output_path.exists():
            self._split_teaching_units(output_path, label="teaching_units")

        if output_path.exists() and self.spec.teach_llm_enabled:
            refined_path = self.workspace / "teaching_units_refined.jsonl"
            if self.spec.resume and refined_path.exists() and self._count_jsonl(refined_path) > 0:
                self.outputs["teaching_units_refined"] = str(refined_path)
            else:
                self._run_teach_llm(input_path=output_path, output_path=refined_path)
                if refined_path.exists():
                    self.outputs["teaching_units_refined"] = str(refined_path)
            if refined_path.exists():
                self._split_teaching_units(refined_path, label="teaching_units_refined")
        teach_outputs = [output_path]
        if self.spec.teach_llm_enabled:
            teach_outputs.append(self.workspace / "teaching_units_refined.jsonl")
        self._write_teach_marker(outputs=teach_outputs)

    @staticmethod
    def _teaching_unit_identity(record: dict[str, Any]) -> tuple[str, str]:
        """Return a stable identity and semantic fingerprint for one unit."""

        stable_id = record.get("unit_id") or record.get("id")
        if stable_id:
            identity_fields = {
                key: record.get(key)
                for key in (
                    "instruction",
                    "input",
                    "output",
                    "source_id",
                    "source_path",
                    "source_file",
                    "source_sha256",
                    "section",
                    "chunk_index",
                    "chunk_total",
                    "char_start",
                    "char_end",
                )
            }
            fingerprint_payload = json.dumps(
                identity_fields,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            return f"stable:{stable_id}", hashlib.sha256(
                fingerprint_payload.encode("utf-8")
            ).hexdigest()

        payload = json.dumps(
            record,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return f"content:{hashlib.sha256(payload.encode('utf-8')).hexdigest()}", payload

    def _merge_teaching_unit_outputs(
        self,
        inputs: Iterable[Path],
        output_path: Path,
    ) -> dict[str, int]:
        """Merge builder outputs without duplicate or conflicting stable units."""

        seen: dict[str, str] = {}
        records = 0
        duplicates = 0
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as out:
            for input_path in inputs:
                with input_path.open("r", encoding="utf-8", errors="replace") as handle:
                    for line_number, raw in enumerate(handle, start=1):
                        if not raw.strip():
                            continue
                        try:
                            record = json.loads(raw)
                        except json.JSONDecodeError as exc:
                            raise RuntimeError(
                                f"Teaching-unit merge found invalid JSON in "
                                f"{input_path}:{line_number}: {exc}"
                            ) from exc
                        if not isinstance(record, dict):
                            raise RuntimeError(
                                f"Teaching-unit merge found a non-object record in "
                                f"{input_path}:{line_number}."
                            )

                        identity, fingerprint = self._teaching_unit_identity(record)
                        previous = seen.get(identity)
                        if previous is not None:
                            if previous != fingerprint and identity.startswith("stable:"):
                                raise RuntimeError(
                                    "Conflicting teaching-unit records share stable "
                                    f"{identity.removeprefix('stable:')} "
                                    f"({input_path}:{line_number})."
                                )
                            duplicates += 1
                            continue
                        seen[identity] = fingerprint
                        out.write(json.dumps(record, ensure_ascii=False) + "\n")
                        records += 1

        return {"records": records, "duplicates_removed": duplicates}

    def step_init_db(self) -> None:
        self._run_script(self._script_path("init_db.py"), step_name="init_db")
        self.outputs["curator_db"] = str(self.workspace / "data_curator.db")

    def _split_teaching_units(self, source_path: Path, *, label: str) -> None:
        if not source_path.exists() or self._count_jsonl(source_path) == 0:
            return
        script = ROOT / "scripts" / "split_teaching_units.py"
        if not script.exists():
            raise FileNotFoundError(f"Missing teaching unit splitter: {script}")
        output_dir = self.workspace / f"{label}_by_source"
        report_path = self.workspace / f"{label}_completeness.json"
        args = [
            "--input",
            str(source_path),
            "--output-dir",
            str(output_dir),
            "--report",
            str(report_path),
        ]
        scan_index = self.workspace / "scan_index.jsonl"
        if scan_index.exists():
            args.extend(["--scan-index", str(scan_index)])
        self._run_script(script, extra_args=args, step_name="teach")
        self.outputs[f"{label}_by_source"] = str(output_dir)
        self.outputs[f"{label}_completeness"] = str(report_path)

    def _write_pipeline_quality_report(self) -> None:
        script = ROOT / "scripts" / "pipeline_quality_report.py"
        if not script.exists():
            raise FileNotFoundError(f"Missing pipeline quality report script: {script}")
        output_path = self.workspace / "pipeline_quality_report.json"
        args = ["--workspace", str(self.workspace), "--output", str(output_path)]
        self._run_script(script, extra_args=args, step_name="quality_report")
        if output_path.exists():
            self.outputs["pipeline_quality_report"] = str(output_path)

    def step_ingest_units(self) -> None:
        marker = self._ingest_marker_path()
        if marker.exists():
            if self._ingest_marker_valid():
                return
            existing = self._teaching_units_count()
            if existing is not None:
                raise RuntimeError(
                    "Found a stale or unverifiable ingest marker beside an existing "
                    "curator database; refusing to ingest again because that could "
                    "duplicate teaching units. Start a fresh run or repair the "
                    "marker with the matching teaching_units.jsonl."
                )
        existing = self._teaching_units_count()
        if existing is not None and existing > 0:
            raise RuntimeError(
                "Curator database already contains teaching units but ingest_units.done "
                "is missing or invalid; refusing to infer successful ingest."
            )
        self._run_script(self._script_path("ingest_teaching_units_jsonl.py"), step_name="ingest_units")
        inserted = self._teaching_units_count() or 0
        self._write_ingest_marker(marker, inserted)

    def step_export_ready(self) -> None:
        output_path = self.workspace / "training_ready_units.jsonl"
        external_script = self.spec.curator_root / "export_training_ready_units.py"
        if external_script.exists() and not self.spec.lite_mode:
            db_path = self.workspace / "data_curator.db"
            ingest_marker = self._ingest_marker_path()
            if not db_path.exists() or not ingest_marker.exists():
                raise RuntimeError(
                    "Full export requires the curator database and an ingest "
                    "marker. Include init_db and ingest_units in the selected "
                    "steps, or resume a run that completed both before "
                    "export_ready."
                )
            # The full curator deliberately writes separate accepted/review/
            # rejected files.  The pipeline contract, however, exposes the
            # accepted dataset under the canonical training_ready_units.jsonl
            # name.  Pass an absolute prefix because child scripts run with
            # the per-run workspace as cwd, then materialize that contract.
            output_prefix = output_path.with_suffix("")
            export_args = ["--output-prefix", str(output_prefix)]
            if self.spec.operator_curated_sources:
                export_args.append("--operator-curated")
            self._run_script(
                external_script,
                extra_args=export_args,
                step_name="export_ready",
            )
            accepted_path = output_prefix.with_name(f"{output_prefix.name}.accepted.jsonl")
            if not accepted_path.exists():
                raise FileNotFoundError(
                    f"Full curator export did not create accepted output: {accepted_path}"
                )
            accepted_records = self._count_jsonl(accepted_path)
            for suffix in ("review", "rejected", "quality-report"):
                candidate = output_prefix.with_name(f"{output_prefix.name}.{suffix}.jsonl")
                if suffix == "quality-report":
                    candidate = output_prefix.with_name(f"{output_prefix.name}.{suffix}.json")
                if candidate.exists():
                    self.outputs[f"training_ready_units_{suffix.replace('-', '_')}"] = str(candidate)
            self.stats["export_ready"] = {
                "records": accepted_records,
                "accepted_path": str(accepted_path),
                "approval_mode": (
                    "operator_curated_source_set"
                    if self.spec.operator_curated_sources
                    else "explicit_review"
                ),
            }
            if accepted_records == 0:
                review_path = output_prefix.with_name(f"{output_prefix.name}.review.jsonl")
                rejected_path = output_prefix.with_name(f"{output_prefix.name}.rejected.jsonl")
                review_count = self._count_jsonl(review_path) if review_path.exists() else 0
                rejected_count = self._count_jsonl(rejected_path) if rejected_path.exists() else 0
                self.stats["export_ready"].update(
                    {
                        "blocked_empty_accepted": True,
                        "review_records": review_count,
                        "rejected_records": rejected_count,
                    }
                )
                raise RuntimeError(
                    "Full curator export produced no accepted teaching units; "
                    f"human review is required ({review_count} review, "
                    f"{rejected_count} rejected)."
                )
            # Materialize the canonical file only after the non-empty contract
            # has passed. A failed empty export must not leave a misleading
            # zero-byte success artifact behind for resume.
            shutil.copyfile(accepted_path, output_path)
            self.outputs["training_ready_units"] = str(output_path)
            self.outputs["training_ready_units_accepted"] = str(accepted_path)
            return

        source_path = self.workspace / "teaching_units_refined.jsonl"
        if not source_path.exists():
            source_path = self.workspace / "teaching_units.jsonl"
        if not source_path.exists():
            raise FileNotFoundError("Missing teaching_units.jsonl for export_ready.")
        current_path = source_path

        if self.spec.teach_quality_enabled:
            quality_path = self.workspace / "teaching_units_quality.jsonl"
            quality_source = current_path
            stats = self._apply_teach_quality(quality_source, quality_path)
            total = stats.get("total", 0)
            kept = stats.get("kept", 0)
            if total and kept == 0:
                if not self.spec.teach_quality_allow_fallback:
                    stats["fallback_used"] = False
                    stats["fallback_blocked"] = True
                    stats["fallback_reason"] = "quality_filter_empty"
                    self.stats["teach_quality"] = stats
                    self.outputs["teaching_units_quality"] = str(quality_path)
                    raise RuntimeError(
                        "Teaching-unit quality gate rejected every unit; "
                        "refusing to export the unfiltered dataset. Review "
                        f"{quality_path} or explicitly use "
                        "--pipeline-teach-quality-allow-fallback."
                    )
                stats["fallback_used"] = True
                stats["fallback_reason"] = "quality_filter_empty_explicitly_allowed"
                current_path = quality_source
            else:
                stats["fallback_used"] = False
                current_path = quality_path
            self.stats["teach_quality"] = stats
            self.outputs["teaching_units_quality"] = str(quality_path)

        if self.spec.rkc_enabled:
            rkc_path = self.workspace / "teaching_units_rkc.jsonl"
            stats = self._apply_rkc_gate(current_path, rkc_path)
            self.stats["rkc"] = stats
            self.outputs["teaching_units_rkc"] = str(rkc_path)
            current_path = rkc_path

        if self.spec.curriculum_enabled:
            stats = self._apply_curriculum_order(current_path, output_path)
            self.stats["curriculum"] = stats
            index_path = stats.get("index_path")
            if index_path:
                self.outputs["curriculum_index"] = index_path
        else:
            shutil.copyfile(current_path, output_path)
        self.outputs["training_ready_units"] = str(output_path)
        if output_path.exists():
            self.stats["export_ready"] = {"records": self._count_jsonl(output_path)}

    def step_quality(self) -> None:
        script = ROOT / "scripts" / "quality_gate.py"
        if not script.exists():
            raise FileNotFoundError(f"Missing quality gate script: {script}")

        try:
            input_path = self._resolve_quality_input()
        except FileNotFoundError as exc:
            if self.spec.lite_mode:
                self.stats["quality"] = {"skipped": True, "reason": str(exc)}
                return
            raise
        output_path = self.workspace / "quality_filtered.jsonl"
        report_path = self.workspace / "quality_report.json"

        args = [
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--report",
            str(report_path),
            "--min-chars",
            str(self.spec.quality_min_chars),
            "--max-chars",
            str(self.spec.quality_max_chars),
        ]
        if self.spec.quality_lang:
            args.extend(["--lang", self.spec.quality_lang])
        if self.spec.quality_keywords_from_dataset:
            args.append("--keywords-from-dataset")
            if self.spec.quality_keyword_field:
                args.extend(["--keyword-field", self.spec.quality_keyword_field])
            args.extend(["--keyword-min-hits", str(self.spec.quality_keyword_min_hits)])

        self._run_script(script, extra_args=args, cwd=self.workspace, step_name="quality")
        self.outputs["quality_filtered"] = str(output_path)
        self.outputs["quality_report"] = str(report_path)
        quality_stats = dict(self.stats.get("quality") or {})
        if output_path.exists():
            quality_stats["records"] = self._count_jsonl(output_path)
        self.stats["quality"] = quality_stats

    def _ingest_marker_path(self) -> Path:
        return self.workspace / "ingest_units.done"

    def _ingest_marker_valid(self) -> bool:
        """Validate ingest completion against both DB state and input bytes."""
        payload = self._read_marker(self._ingest_marker_path())
        if not isinstance(payload, dict):
            return False
        try:
            marked_count = int(payload.get("inserted"))
        except (TypeError, ValueError):
            return False
        database_count = self._teaching_units_count()
        if database_count is None or marked_count != database_count:
            return False
        input_path = self.workspace / "teaching_units.jsonl"
        marked_hash = payload.get("input_sha256")
        if input_path.exists():
            if not isinstance(marked_hash, str) or marked_hash != self._hash_file(input_path):
                return False
        elif marked_hash:
            return False
        return True

    def _write_ingest_marker(self, path: Path, inserted: int) -> None:
        payload = {
            "inserted": int(inserted),
            "completed_at": _now_iso(),
        }
        input_path = self.workspace / "teaching_units.jsonl"
        if input_path.exists():
            payload["input_sha256"] = self._hash_file(input_path)
        path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")

    def _extract_marker_path(self) -> Path:
        return self.workspace / "extract.done"

    def _write_extract_marker(
        self,
        *,
        output_mode: str,
        output: Path,
        transcribe_merged: Optional[bool] = None,
        transcribe_marker: Optional[Dict[str, Any]] = None,
    ) -> None:
        payload = {
            "output_mode": output_mode,
            "output": str(output),
            "completed_at": _now_iso(),
        }
        if transcribe_merged is not None:
            payload["transcribe_merged"] = bool(transcribe_merged)
            if transcribe_merged:
                payload["transcribe_merge_completed_at"] = _now_iso()
        if transcribe_marker:
            payload["transcribe_marker_completed_at"] = transcribe_marker.get("completed_at")
            try:
                payload["transcribe_records"] = int(transcribe_marker.get("records") or 0)
            except (TypeError, ValueError):
                payload["transcribe_records"] = 0
        path = self._extract_marker_path()
        path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        self.outputs["extract_marker"] = str(path)

    def _update_extract_stats(self, output_path: Optional[Path] = None) -> None:
        count_path = self._extracted_output_file()
        if not count_path.exists():
            if output_path is None:
                output_path = Path(self.outputs.get("extracted_text", str(count_path)))
            count_path = output_path
        stats = self.stats.setdefault("extract", {})
        if count_path and count_path.exists():
            stats["records"] = self._count_jsonl(count_path)
        error_path_value = self.outputs.get("extract_errors")
        if error_path_value:
            error_path = Path(error_path_value)
            if error_path.exists():
                stats["error_report"] = str(error_path)
                diagnostics = 0
                recovered = 0
                failures = 0
                quarantined = 0
                with error_path.open("r", encoding="utf-8") as handle:
                    for raw_line in handle:
                        if not raw_line.strip():
                            continue
                        diagnostics += 1
                        try:
                            report = json.loads(raw_line)
                        except json.JSONDecodeError:
                            failures += 1
                            continue
                        if isinstance(report, dict) and report.get("quarantined") is True:
                            quarantined += 1
                            continue
                        if isinstance(report, dict) and report.get("recovered") is True:
                            recovered += 1
                        else:
                            failures += 1
                # ``errors`` retains the historical key but now means
                # unrecovered failures.  Intermediate extractor fallbacks are
                # exposed separately so a successful run is not falsely red.
                stats["diagnostics"] = diagnostics
                stats["recoveries"] = recovered
                stats["failures"] = failures
                stats["errors"] = failures
                if quarantined:
                    stats["quarantined"] = quarantined

    def _build_marker_path(self) -> Path:
        return self.workspace / "build.done"

    def _write_build_marker(self, *, output: Path) -> None:
        payload = {
            "output": str(output),
            "completed_at": _now_iso(),
        }
        path = self._build_marker_path()
        path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        self.outputs["build_marker"] = str(path)

    def _chunk_marker_path(self) -> Path:
        return self.workspace / "chunk.done"

    def _write_chunk_marker(self, *, output_mode: str, output: Path) -> None:
        payload = {
            "output_mode": output_mode,
            "output": str(output),
            "completed_at": _now_iso(),
        }
        path = self._chunk_marker_path()
        path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        self.outputs["chunk_marker"] = str(path)

    def _dedup_marker_path(self) -> Path:
        return self.workspace / "dedup.done"

    def _write_dedup_marker(self, *, output_mode: str, output: Path) -> None:
        payload = {
            "output_mode": output_mode,
            "output": str(output),
            "completed_at": _now_iso(),
        }
        path = self._dedup_marker_path()
        path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        self.outputs["dedup_marker"] = str(path)

    def _teach_marker_path(self) -> Path:
        return self.workspace / "teach.done"

    def _write_teach_marker(self, *, outputs: List[Path]) -> None:
        payload = {
            "outputs": [str(path) for path in outputs],
            "completed_at": _now_iso(),
        }
        path = self._teach_marker_path()
        path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        self.outputs["teach_marker"] = str(path)

    def _transcribe_marker_path(self) -> Path:
        return self.workspace / "transcribe.done"

    def _write_transcribe_marker(
        self,
        *,
        records: int,
        output_mode: str,
        output: Path,
        fast_transcribe: bool,
    ) -> None:
        payload = {
            "records": int(records),
            "output_mode": output_mode,
            "output": str(output),
            "fast_transcribe": bool(fast_transcribe),
            "completed_at": _now_iso(),
        }
        path = self._transcribe_marker_path()
        path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        self.outputs["transcribe_marker"] = str(path)

    @staticmethod
    def _read_marker(path: Path) -> Optional[Dict[str, Any]]:
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _read_extract_marker(self) -> Optional[Dict[str, Any]]:
        return self._read_marker(self._extract_marker_path())

    def _read_transcribe_marker(self) -> Optional[Dict[str, Any]]:
        return self._read_marker(self._transcribe_marker_path())

    def _teaching_units_count(self) -> Optional[int]:
        db_path = self.workspace / "data_curator.db"
        if not db_path.exists():
            return None
        try:
            import duckdb
        except Exception:
            return None
        try:
            con = duckdb.connect(str(db_path))
            row = con.execute("select count(*) from teaching_units").fetchone()
            con.close()
            if row:
                return int(row[0])
        except Exception:
            return None
        return None

    def step_evaluate(self) -> None:
        input_path = self._resolve_training_dataset()
        if input_path is None or not input_path.exists():
            if self.spec.lite_mode:
                self.stats["evaluate"] = {"skipped": True, "reason": "No dataset found for evaluation."}
                return
            raise FileNotFoundError("No dataset found for evaluation.")

        report_path = self.workspace / "eval_report.json"
        stats = self._compute_eval_report(input_path, self.spec.evaluation_max_records)
        report_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

        self.outputs["eval_report"] = str(report_path)
        self.stats["evaluate"] = {
            "records": stats.get("records", 0),
            "limited": stats.get("limited", False),
            "langdetect_available": stats.get("langdetect_available", False),
        }

        if self.spec.teaching_gold_path:
            evaluator = ROOT / "scripts" / "evaluate_teaching_units.py"
            gold_path = Path(self.spec.teaching_gold_path).expanduser()
            if not gold_path.is_absolute():
                project_candidate = ROOT / gold_path
                gold_path = project_candidate if project_candidate.exists() else Path.cwd() / gold_path
            if not gold_path.exists():
                raise FileNotFoundError(f"Missing teaching gold specification: {gold_path}")
            if not evaluator.exists():
                raise FileNotFoundError(f"Missing teaching gold evaluator: {evaluator}")
            gold_report = self.workspace / "teaching_gold_report.json"
            args = [
                "--input",
                str(input_path),
                "--gold",
                str(gold_path),
                "--report",
                str(gold_report),
            ]
            if self.spec.teaching_gold_manual_review_path:
                review_path = Path(self.spec.teaching_gold_manual_review_path).expanduser()
                if not review_path.is_absolute():
                    project_candidate = ROOT / review_path
                    review_path = project_candidate if project_candidate.exists() else Path.cwd() / review_path
                args.extend(["--manual-review", str(review_path)])
            self._run_script(evaluator, extra_args=args, step_name="evaluate")
            self.outputs["teaching_gold_report"] = str(gold_report)
            try:
                gold_payload = json.loads(gold_report.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                gold_payload = {}
            self.stats["teaching_gold"] = {
                "status": gold_payload.get("status"),
                "automated_pass": gold_payload.get("automated_pass"),
                "manual_review_pending": gold_payload.get("manual_review_pending"),
                "metrics": gold_payload.get("metrics", {}),
            }

    def step_wrap(self) -> None:
        self._run_script(self._script_path("wrap_for_mistral_instruct.py"), step_name="wrap")
        self.outputs["training_mistral_instruct"] = str(
            self.workspace / "training_mistral_instruct.jsonl"
        )

    def step_train(self) -> None:
        dataset_path = self._resolve_training_dataset()
        if dataset_path is None:
            if self.spec.lite_mode:
                self.stats["train"] = {"skipped": True, "reason": "No training dataset found for train step."}
                return
            raise FileNotFoundError("No training dataset found for train step.")
        dataset_path = self._materialize_training_dataset(dataset_path)

        output_dir = self._resolve_training_output_dir()
        output_dir.mkdir(parents=True, exist_ok=True)
        script = self.spec.training_script
        args: List[str] = []
        if script:
            if not script.exists():
                raise FileNotFoundError(f"Missing training script: {script}")
            args = [
                "--dataset",
                str(dataset_path),
                "--output-dir",
                str(output_dir),
            ]
            if self.spec.training_model_id:
                args.extend(["--model-id", self.spec.training_model_id])
            if self.spec.training_extra_args:
                args.extend(self.spec.training_extra_args)
            self.stats["training_engine"] = "script"
        else:
            plan = build_training_plan(
                engine_name=self.spec.training_engine,
                dataset_path=dataset_path,
                output_dir=output_dir,
                model_id=self.spec.training_model_id,
                extra_args=self.spec.training_extra_args,
            )
            script = plan.script_path
            args = plan.args
            self.stats["training_engine"] = plan.engine

        if self.spec.training_allow_download and script and script.name in {
            "train_unsloth.py",
            "train_transformers.py",
        }:
            args.append("--allow-download")

        if self.spec.allow_cpu:
            args.append("--allow-cpu")

        self._run_script(script, extra_args=args, cwd=self.workspace, step_name="train")
        self.outputs["trained_model"] = str(output_dir)

        engine_name = self.stats.get("training_engine") or "script"
        status = collect_training_status(output_dir, engine_name=engine_name)
        report_path = write_training_report(
            output_dir=output_dir,
            status=status,
            dataset_path=dataset_path,
            model_id=self.spec.training_model_id,
            args=args,
            script_path=script,
            run_id=self.run_id,
        )
        export_path = export_training_manifest(output_dir)
        self.outputs["training_report"] = str(report_path)
        self.outputs["training_export"] = str(export_path)
        self.stats["training_status"] = status.status

    def _tune_transcribe_for_performance(self, effective_preset: str) -> None:
        engine = (self.spec.transcribe_engine or "auto").strip().lower()
        if engine not in {"auto", "faster-whisper"}:
            return
        tuning: Dict[str, object] = {}
        if effective_preset == "max-performance":
            if self.spec.transcribe_faster_whisper_batch_size <= 0:
                self.spec.transcribe_faster_whisper_batch_size = 4
                tuning["batch_size"] = 4
            if self.spec.transcribe_max_chars < 300_000:
                self.spec.transcribe_max_chars = 400_000
                tuning["max_chars"] = 400_000
            compute_type = (self.spec.transcribe_faster_whisper_compute_type or "").strip().lower()
            if not compute_type:
                self.spec.transcribe_faster_whisper_compute_type = "float16"
                tuning["compute_type"] = "float16"
            if self.spec.fast_transcribe_enabled and self.spec.fast_transcribe_preextract is None:
                self.spec.fast_transcribe_preextract = True
                self.spec.fast_transcribe_preextract_allow_fallback = True
                fast_tuning = self.stats.setdefault("fast_transcribe_tuning", {})
                fast_tuning["preextract"] = True
                fast_tuning["preextract_allow_fallback"] = True

        if self.spec.transcribe_auto_tune or effective_preset == "max-performance":
            tuner_updates = self._apply_transcribe_tuner()
            tuning.update(tuner_updates)
            fast_tuning = self._apply_fast_transcribe_tuner()
            if fast_tuning:
                self.stats.setdefault("fast_transcribe_tuning", {}).update(fast_tuning)

        if effective_preset == "max-performance" and self.spec.fast_transcribe_enabled:
            fast_tuning = self.stats.setdefault("fast_transcribe_tuning", {})
            if self.spec.fast_transcribe_batch_size < 6:
                self.spec.fast_transcribe_batch_size = 6
                fast_tuning["batch_size"] = 6
            if self.spec.fast_transcribe_beam_size > 3:
                self.spec.fast_transcribe_beam_size = 3
                fast_tuning["beam_size"] = 3
            if self.spec.fast_transcribe_chunk_length < 45:
                self.spec.fast_transcribe_chunk_length = 45.0
                fast_tuning["chunk_length"] = 45.0
            if self.spec.fast_transcribe_preextract_workers < 4:
                cpu_count = os.cpu_count() or 4
                worker_target = min(6, max(4, cpu_count // 2))
                self.spec.fast_transcribe_preextract_workers = worker_target
                fast_tuning["preextract_workers"] = worker_target

        if tuning:
            self.stats.setdefault("transcribe_tuning", {}).update(tuning)

    def _apply_transcribe_quality_preset(self) -> None:
        preset = (self.spec.transcribe_quality_preset or "").strip().lower()
        if preset in {"", "auto", "balanced"}:
            return
        if preset not in {"max-accuracy", "high-accuracy"}:
            return
        updates: Dict[str, object] = {"preset": preset}
        gpu_memory = detect_gpu_memory_gb(device=self.spec.transcribe_device)
        updates["gpu_memory_gb"] = gpu_memory
        subtitle_policy = (self.spec.transcribe_subtitle_policy or "").strip().lower()
        if not subtitle_policy:
            if self.spec.transcribe_prefer_subtitles:
                subtitle_policy = "prefer"
            elif preset == "max-accuracy":
                subtitle_policy = "require"
            else:
                subtitle_policy = "prefer"
            self.spec.transcribe_subtitle_policy = subtitle_policy
        ocr_policy = (self.spec.transcribe_ocr_policy or "").strip().lower()
        if not ocr_policy:
            ocr_policy = "force" if preset == "max-accuracy" else "heuristic"
            self.spec.transcribe_ocr_policy = ocr_policy
        self.spec.fast_transcribe_enabled = False
        self.spec.transcribe_auto_tune = False
        self.spec.transcribe_engine = "faster-whisper"
        self.spec.transcribe_faster_whisper_compute_type = "float32"
        self.spec.transcribe_faster_whisper_vad_filter = False
        if preset == "max-accuracy":
            self.spec.transcribe_faster_whisper_beam_size = max(
                5, int(self.spec.transcribe_faster_whisper_beam_size or 0)
            )
            self.spec.transcribe_faster_whisper_batch_size = 1
            if not self.spec.transcribe_model or self.spec.transcribe_model == "small":
                if gpu_memory and gpu_memory >= 11.5:
                    self.spec.transcribe_model = "large-v3"
                elif gpu_memory and gpu_memory >= 5.5:
                    self.spec.transcribe_model = "medium"
                else:
                    self.spec.transcribe_model = "small"
            if subtitle_policy != "off":
                if not self.spec.transcribe_subtitle_quality_check:
                    self.spec.transcribe_subtitle_quality_check = True
                if self.spec.transcribe_subtitle_min_alnum_ratio <= 0:
                    self.spec.transcribe_subtitle_min_alnum_ratio = 0.2
                if self.spec.transcribe_subtitle_max_repeat_line_ratio <= 0:
                    self.spec.transcribe_subtitle_max_repeat_line_ratio = 0.6
                if not self.spec.transcribe_subtitle_audit_fallback:
                    self.spec.transcribe_subtitle_audit_fallback = True
        else:
            self.spec.transcribe_faster_whisper_beam_size = max(
                3, int(self.spec.transcribe_faster_whisper_beam_size or 0)
            )
            self.spec.transcribe_faster_whisper_batch_size = 2
            if not self.spec.transcribe_model or self.spec.transcribe_model == "small":
                if gpu_memory and gpu_memory >= 5.5:
                    self.spec.transcribe_model = "medium"
                else:
                    self.spec.transcribe_model = "small"
            if subtitle_policy != "off":
                if not self.spec.transcribe_subtitle_quality_check:
                    self.spec.transcribe_subtitle_quality_check = True
                if self.spec.transcribe_subtitle_min_alnum_ratio <= 0:
                    self.spec.transcribe_subtitle_min_alnum_ratio = 0.15
                if self.spec.transcribe_subtitle_max_repeat_line_ratio <= 0:
                    self.spec.transcribe_subtitle_max_repeat_line_ratio = 0.75
        updates["engine"] = self.spec.transcribe_engine
        updates["model"] = self.spec.transcribe_model
        updates["compute_type"] = self.spec.transcribe_faster_whisper_compute_type
        updates["beam_size"] = self.spec.transcribe_faster_whisper_beam_size
        updates["batch_size"] = self.spec.transcribe_faster_whisper_batch_size
        updates["fast_transcribe_enabled"] = self.spec.fast_transcribe_enabled
        updates["subtitle_policy"] = self.spec.transcribe_subtitle_policy
        updates["subtitle_quality_check"] = self.spec.transcribe_subtitle_quality_check
        updates["subtitle_min_alnum_ratio"] = self.spec.transcribe_subtitle_min_alnum_ratio
        updates["subtitle_max_repeat_line_ratio"] = self.spec.transcribe_subtitle_max_repeat_line_ratio
        updates["subtitle_audit_fallback"] = self.spec.transcribe_subtitle_audit_fallback
        updates["ocr_policy"] = self.spec.transcribe_ocr_policy
        self.stats.setdefault("transcribe_quality_preset", {}).update(updates)

    def _apply_transcribe_tuner(self) -> Dict[str, object]:
        gpu_memory = detect_gpu_memory_gb(device=self.spec.transcribe_device)
        recommended = recommend_faster_whisper_settings(
            gpu_memory_gb=gpu_memory,
            current_batch_size=self.spec.transcribe_faster_whisper_batch_size,
            current_beam_size=self.spec.transcribe_faster_whisper_beam_size,
            current_cpu_threads=self.spec.transcribe_faster_whisper_cpu_threads,
            current_compute_type=(self.spec.transcribe_faster_whisper_compute_type or "").strip(),
            supports_batch_size=faster_whisper_supports_batch_size(),
        )
        if not recommended:
            return {}

        if "batch_size" in recommended:
            self.spec.transcribe_faster_whisper_batch_size = int(recommended["batch_size"])  # type: ignore[arg-type]
        if "beam_size" in recommended:
            self.spec.transcribe_faster_whisper_beam_size = int(recommended["beam_size"])  # type: ignore[arg-type]
        if "cpu_threads" in recommended:
            self.spec.transcribe_faster_whisper_cpu_threads = int(recommended["cpu_threads"])  # type: ignore[arg-type]
        if "compute_type" in recommended:
            self.spec.transcribe_faster_whisper_compute_type = str(recommended["compute_type"])  # type: ignore[arg-type]

        return recommended

    def _apply_fast_transcribe_tuner(self) -> Dict[str, object]:
        if not self.spec.fast_transcribe_enabled:
            return {}
        gpu_memory = detect_gpu_memory_gb(device=self.spec.transcribe_device)
        recommended = recommend_faster_whisper_settings(
            gpu_memory_gb=gpu_memory,
            current_batch_size=self.spec.fast_transcribe_batch_size,
            current_beam_size=self.spec.fast_transcribe_beam_size,
            current_cpu_threads=0,
            current_compute_type=(self.spec.fast_transcribe_compute_type or "").strip(),
            supports_batch_size=faster_whisper_supports_batch_size(),
        )
        if not recommended:
            return {}

        if "batch_size" in recommended:
            self.spec.fast_transcribe_batch_size = int(recommended["batch_size"])  # type: ignore[arg-type]
        if "beam_size" in recommended:
            self.spec.fast_transcribe_beam_size = int(recommended["beam_size"])  # type: ignore[arg-type]
        if "compute_type" in recommended:
            self.spec.fast_transcribe_compute_type = str(recommended["compute_type"])  # type: ignore[arg-type]
        recommended.pop("cpu_threads", None)
        return recommended

    def _load_fast_transcribe_candidates(self, input_path: Path) -> List[Path]:
        candidates: List[Path] = []
        if not input_path.exists():
            return candidates
        with input_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except Exception:
                    continue
                path_value = entry.get("path") or entry.get("source_path") or entry.get("name")
                if not path_value:
                    continue
                path = Path(path_value).expanduser()
                if not path.is_absolute():
                    path = (self.workspace / path).resolve()
                if path not in candidates:
                    candidates.append(path)
        return candidates

    def _split_fast_transcribe_inputs(self, input_path: Path) -> Tuple[List[Path], Optional[Path]]:
        media_candidates: List[Path] = []
        non_media_entries: List[Dict[str, object]] = []
        media_exts = MEDIA_AUDIO_EXT | MEDIA_VIDEO_EXT
        if not input_path.exists():
            return media_candidates, None
        with input_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except Exception:
                    continue
                path_value = entry.get("path") or entry.get("source_path") or entry.get("name")
                if not path_value:
                    continue
                path = Path(str(path_value)).expanduser()
                if not path.is_absolute():
                    path = (self.workspace / path).resolve()
                if path.suffix.lower() in media_exts:
                    if path not in media_candidates:
                        media_candidates.append(path)
                else:
                    non_media_entries.append(entry)
        if not non_media_entries:
            return media_candidates, None
        non_media_path = self.workspace / "transcribe_non_media.jsonl"
        non_media_path.write_text(
            "\n".join(json.dumps(entry, ensure_ascii=False) for entry in non_media_entries) + "\n",
            encoding="utf-8",
        )
        return media_candidates, non_media_path

    def _run_fast_transcribe(
        self,
        *,
        candidates: List[Path],
        output_mode: str,
        output_path: Path,
        output_dir: Optional[Path],
    ) -> Optional[Dict[str, object]]:
        if not candidates:
            return None
        self._ensure_cuda_libs()
        denylist_path = self.spec.denylist_file or (self.workspace / "transcribe_denylist.txt")
        denylist_patterns = self._load_filter_patterns([], denylist_path) if denylist_path else []
        config = FastTranscriberConfig(
            model_id=self.spec.fast_transcribe_model_id,
            device=self.spec.transcribe_device,
            compute_type=self.spec.fast_transcribe_compute_type,
            beam_size=self.spec.fast_transcribe_beam_size,
            temperature=self.spec.fast_transcribe_temperature,
            chunk_length=self.spec.fast_transcribe_chunk_length,
            batch_size=self.spec.fast_transcribe_batch_size,
            vad_filter=True,
        )
        stats = transcribe_candidates(
            candidates=candidates,
            output_mode=output_mode,
            output_path=output_path,
            output_dir=output_dir,
            config=config,
            language=self.spec.transcribe_language,
            deny_keywords=self.spec.fast_transcribe_deny_keywords,
            denylist_patterns=denylist_patterns,
            denylist_path=denylist_path,
            drop_garbled=True,
            preextract_audio=bool(self.spec.fast_transcribe_preextract),
            preextract_dir=self.spec.fast_transcribe_preextract_dir,
            preextract_workers=self.spec.fast_transcribe_preextract_workers,
            preextract_hwaccel=self.spec.fast_transcribe_preextract_hwaccel,
            preextract_keep=self.spec.fast_transcribe_preextract_keep,
            preextract_allow_fallback=self.spec.fast_transcribe_preextract_allow_fallback,
            preextract_ffprobe_binary=self.spec.ffprobe_binary,
            skip_existing=self.spec.resume,
        )
        target = output_dir if output_dir else output_path
        self.outputs["transcribed_text"] = str(target)
        self.stats.setdefault("fast_transcribe", {}).update(stats)
        return stats

    def step_transcribe(self) -> None:
        script = ROOT / "scripts" / "transcribe_media.py"
        if not script.exists():
            raise FileNotFoundError(f"Missing transcribe script: {script}")

        input_path = self._resolve_transcribe_input_path()
        if not input_path:
            if self.spec.lite_mode:
                self.stats["transcribe"] = {
                    "skipped": True,
                    "reason": "Missing train_candidates.jsonl and scan_index.jsonl.",
                }
                return
            raise FileNotFoundError("Missing train_candidates.jsonl for transcription.")
        input_path = self._order_transcribe_input_by_language(input_path)
        original_input_path = input_path

        scan_index = self.workspace / "scan_index.jsonl"
        if scan_index.exists():
            self._build_auto_denylist_from_scan(scan_index, force=False)

        is_large_run = self._is_large_transcribe_run(input_path)
        requested_preset = (self.spec.performance_preset or "balanced").strip().lower()
        effective_preset = requested_preset
        if requested_preset == "auto" and is_large_run:
            effective_preset = "max-performance"
            self.spec.performance_preset = effective_preset
        self._tune_transcribe_for_performance(effective_preset)
        self._apply_transcribe_quality_preset()
        subtitle_policy = (self.spec.transcribe_subtitle_policy or "").strip().lower()
        if not subtitle_policy:
            subtitle_policy = "prefer" if self.spec.transcribe_prefer_subtitles else "off"
            self.spec.transcribe_subtitle_policy = subtitle_policy
        if not self.spec.transcribe_ocr_policy:
            self.spec.transcribe_ocr_policy = "heuristic"
        if subtitle_policy in {"prefer", "require"} and self.spec.fast_transcribe_enabled:
            self.spec.fast_transcribe_enabled = False
            self.stats.setdefault("transcribe_subtitle_preference", {})[
                "fast_transcribe_disabled"
            ] = True
        output_mode = self._resolve_transcribe_output_mode(input_path)
        output_path = self._transcribed_output_file()
        output_dir = self._transcribed_output_dir() if output_mode == "per-file" else None
        if self.spec.transcribe_subtitle_audit:
            audit_path = (
                self.spec.transcribe_subtitle_audit_output
                if self.spec.transcribe_subtitle_audit_output
                else output_path.with_name("subtitle_audit.jsonl")
            )
            self.outputs["subtitle_audit"] = str(audit_path)
        if subtitle_policy in {"prefer", "require"} or self.spec.transcribe_subtitle_missing_path:
            missing_path = self.spec.transcribe_subtitle_missing_path
            if not missing_path:
                missing_path = output_path.with_name("subtitle_missing.jsonl")
                self.spec.transcribe_subtitle_missing_path = missing_path
            self.outputs["subtitle_missing"] = str(missing_path)
        fast_stats = None
        fast_transcribe_used = False
        fast_transcribe_attempted = False
        if (
            self.spec.fast_transcribe_enabled
            and (self.spec.transcribe_engine or "auto").strip().lower() in {"auto", "faster-whisper"}
        ):
            fast_transcribe_attempted = True
            media_candidates, non_media_path = self._split_fast_transcribe_inputs(input_path)
            try:
                fast_stats = self._run_fast_transcribe(
                    candidates=media_candidates,
                    output_mode=output_mode,
                    output_path=output_path,
                    output_dir=output_dir,
                )
            except Exception as exc:
                self.stats.setdefault("fast_transcribe_errors", []).append(str(exc))
            if fast_stats and fast_stats.get("records"):
                fast_transcribe_used = True
            if fast_transcribe_used and not non_media_path:
                transcribe_stats = {
                    "records": fast_stats["records"],
                    "input": str(input_path),
                    "output_mode": output_mode,
                    "performance_preset": (self.spec.performance_preset or "balanced"),
                    "performance_preset_requested": requested_preset,
                    "performance_preset_effective": effective_preset,
                    "large_run": is_large_run,
                    "fast_transcribe": True,
                    "fast_stats": fast_stats,
                }
                self.stats["transcribe"] = transcribe_stats
                output_target = output_dir if output_mode == "per-file" and output_dir else output_path
                self._write_transcribe_marker(
                    records=int(fast_stats["records"]),
                    output_mode=output_mode,
                    output=output_target,
                    fast_transcribe=True,
                )
                return
            if fast_transcribe_used:
                if non_media_path:
                    input_path = non_media_path
            if media_candidates and not (fast_stats and fast_stats.get("records")):
                self.stats.setdefault("fast_transcribe_errors", []).append(
                    "Fast transcriber produced no records."
                )
                if fast_transcribe_attempted:
                    self.stats.setdefault("fast_transcribe_fallback", {}).update(
                        {
                            "mode": "full_transcribe",
                            "reason": "fast_transcribe_failed",
                        }
                    )
                    input_path = original_input_path
        args = [
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--output-mode",
            output_mode,
            "--engine",
            self.spec.transcribe_engine,
            "--model",
            self.spec.transcribe_model,
            "--device",
            self.spec.transcribe_device,
            "--max-chars",
            str(self.spec.transcribe_max_chars),
        ]
        if subtitle_policy and subtitle_policy != "off":
            args.extend(["--subtitle-policy", subtitle_policy])
        elif self.spec.transcribe_prefer_subtitles:
            args.append("--prefer-subtitles")
        if self.spec.transcribe_subtitle_quality_check:
            args.append("--subtitle-quality-check")
        if self.spec.transcribe_subtitle_min_chars:
            args.extend(["--subtitle-min-chars", str(self.spec.transcribe_subtitle_min_chars)])
        if self.spec.transcribe_subtitle_min_words > 0:
            args.extend(["--subtitle-min-words", str(self.spec.transcribe_subtitle_min_words)])
        if self.spec.transcribe_subtitle_min_alnum_ratio > 0:
            args.extend(
                [
                    "--subtitle-min-alnum-ratio",
                    str(self.spec.transcribe_subtitle_min_alnum_ratio),
                ]
            )
        if self.spec.transcribe_subtitle_max_repeat_line_ratio > 0:
            args.extend(
                [
                    "--subtitle-max-repeat-line-ratio",
                    str(self.spec.transcribe_subtitle_max_repeat_line_ratio),
                ]
            )
        if self.spec.transcribe_subtitle_audit:
            args.append("--subtitle-audit")
        if self.spec.transcribe_subtitle_audit_threshold:
            args.extend(
                [
                    "--subtitle-audit-threshold",
                    str(self.spec.transcribe_subtitle_audit_threshold),
                ]
            )
        if self.spec.transcribe_subtitle_audit_fallback:
            args.append("--subtitle-audit-fallback")
        if self.spec.transcribe_subtitle_audit_output:
            args.extend(["--subtitle-audit-output", str(self.spec.transcribe_subtitle_audit_output)])
        if self.spec.transcribe_subtitle_missing_path:
            args.extend(
                ["--subtitle-missing-path", str(self.spec.transcribe_subtitle_missing_path)]
            )
        if self.spec.transcribe_ocr_policy:
            args.extend(["--ocr-policy", self.spec.transcribe_ocr_policy])
        if self.spec.transcribe_faster_whisper_batch_size > 0:
            args.extend(
                [
                    "--faster-whisper-batch-size",
                    str(self.spec.transcribe_faster_whisper_batch_size),
                ]
            )
        if self.spec.transcribe_faster_whisper_beam_size > 0:
            args.extend(
                [
                    "--faster-whisper-beam-size",
                    str(self.spec.transcribe_faster_whisper_beam_size),
                ]
            )
        if self.spec.transcribe_faster_whisper_compute_type:
            args.extend(
                [
                    "--faster-whisper-compute-type",
                    self.spec.transcribe_faster_whisper_compute_type,
                ]
            )
        if self.spec.transcribe_faster_whisper_cpu_threads > 0:
            args.extend(
                [
                    "--faster-whisper-cpu-threads",
                    str(self.spec.transcribe_faster_whisper_cpu_threads),
                ]
            )
        if self.spec.transcribe_faster_whisper_vad_filter:
            args.append("--faster-whisper-vad-filter")
        if output_dir:
            args.extend(["--output-dir", str(output_dir)])
        if fast_transcribe_used and output_mode == "single":
            args.append("--resume")
        if self.spec.resume and (
            (output_mode == "single" and output_path.exists())
            or (output_mode == "per-file" and output_dir and output_dir.exists())
        ):
            args.append("--resume")
        if self.spec.transcribe_language:
            args.extend(["--language", self.spec.transcribe_language])
        if self.spec.transcribe_auto_language:
            args.append("--auto-language")
            args.extend(["--language-detect-model", self.spec.transcribe_language_detect_model])
            args.extend(
                ["--language-detect-seconds", str(self.spec.transcribe_language_detect_seconds)]
            )
        if self.spec.transcribe_language_map:
            args.extend(["--language-map", self.spec.transcribe_language_map])
        if self.spec.transcribe_ocr_pdf:
            args.append("--ocr-pdf")
            args.extend(["--ocr-engine", self.spec.transcribe_ocr_engine])
            args.extend(["--ocr-lang", self.spec.transcribe_ocr_lang])
            if self.spec.transcribe_ocr_tessdata:
                args.extend(["--ocr-tessdata-prefix", self.spec.transcribe_ocr_tessdata])
        if self.spec.transcribe_pdf_images:
            args.append("--pdf-images")
            if self.spec.transcribe_pdf_images_dir:
                args.extend(["--pdf-images-dir", str(self.spec.transcribe_pdf_images_dir)])
        if self.spec.transcribe_prefer_subtitles:
            args.append("--prefer-subtitles")
            if self.spec.transcribe_subtitle_min_chars > 0:
                args.extend(
                    ["--subtitle-min-chars", str(self.spec.transcribe_subtitle_min_chars)]
                )

        denylist_path = self.workspace / "transcribe_denylist.txt"
        args.extend(["--denylist-path", str(denylist_path)])

        env = self._build_cuda_env()
        self._run_script(script, extra_args=args, cwd=self.workspace, env=env, step_name="transcribe")
        transcribe_stats = {
            "records": 0,
            "input": str(input_path),
            "output_mode": output_mode,
            "performance_preset": (self.spec.performance_preset or "balanced"),
            "performance_preset_requested": requested_preset,
            "performance_preset_effective": effective_preset,
            "large_run": is_large_run,
        }
        if output_dir and output_dir.exists():
            self.outputs["transcribed_text"] = str(output_dir)
            transcribe_stats["records"] = self._count_jsonl(output_dir)
        elif output_path.exists():
            self.outputs["transcribed_text"] = str(output_path)
            transcribe_stats["records"] = self._count_jsonl(output_path)
        if denylist_path.exists():
            self.outputs["transcribe_denylist"] = str(denylist_path)
            transcribe_stats["denylist"] = str(denylist_path)
        self.stats["transcribe"] = transcribe_stats
        output_target = output_dir if output_mode == "per-file" and output_dir else output_path
        self._write_transcribe_marker(
            records=int(transcribe_stats.get("records") or 0),
            output_mode=output_mode,
            output=output_target,
            fast_transcribe=False,
        )

    def _run_teach_llm(self, *, input_path: Path, output_path: Path) -> None:
        script = ROOT / "scripts" / "refine_teaching_units.py"
        if not script.exists():
            raise FileNotFoundError(f"Missing teaching unit refiner: {script}")

        provider = self.spec.teach_llm_provider
        if not provider or provider == "none":
            raise ValueError("teach_llm_enabled requires a valid LLM provider.")

        args = [
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--provider",
            provider,
            "--max-new-tokens",
            str(self.spec.teach_llm_max_new_tokens),
            "--max-output-chars",
            str(self.spec.teach_llm_max_output_chars),
            "--temperature",
            str(self.spec.teach_llm_temperature),
            "--thinking-mode",
            self.spec.teach_llm_thinking_mode,
            "--quote-min-words",
            str(self.spec.teach_llm_quote_min_words),
            "--max-retries",
            str(self.spec.teach_llm_max_retries),
        ]
        if self.spec.teach_llm_require_quote:
            args.append("--require-quote")
        else:
            args.append("--allow-no-quote")
        if self.spec.teach_llm_languages:
            args.extend(["--languages", ",".join(self.spec.teach_llm_languages)])
        if self.spec.teach_llm_max_units:
            args.extend(["--max-units", str(self.spec.teach_llm_max_units)])
        if self.spec.teach_llm_boost_mode:
            args.extend(["--boost-mode", self.spec.teach_llm_boost_mode])
        if self.spec.teach_llm_boost_use_llm:
            args.append("--boost-use-llm")
        if self.spec.teach_llm_boost_language:
            args.extend(["--boost-language", self.spec.teach_llm_boost_language])
        if provider == "llama_cpp":
            if not self.spec.teach_llm_model_path:
                raise ValueError("teach_llm_model_path is required for llama_cpp.")
            args.extend(["--model-path", self.spec.teach_llm_model_path])
            if self.spec.teach_llm_llama_binary:
                args.extend(["--llama-binary", self.spec.teach_llm_llama_binary])
            args.extend(["--context-length", str(self.spec.teach_llm_context_length)])
            args.extend(["--gpu-layers", str(self.spec.teach_llm_gpu_layers)])
            args.extend(["--threads", str(self.spec.teach_llm_threads)])
        elif provider == "transformers":
            if not self.spec.teach_llm_model_id:
                raise ValueError("teach_llm_model_id is required for transformers.")
            args.extend(["--model-id", self.spec.teach_llm_model_id])
            if self.spec.teach_llm_device:
                args.extend(["--device", self.spec.teach_llm_device])
            if self.spec.teach_llm_quantization:
                args.extend(["--quantization", self.spec.teach_llm_quantization])
            if self.spec.teach_llm_max_gpu_memory_gb:
                args.extend(["--max-gpu-memory-gb", str(self.spec.teach_llm_max_gpu_memory_gb)])
        else:
            raise ValueError(f"Unsupported teach LLM provider: {provider}")

        self._run_script(script, extra_args=args, cwd=self.workspace, step_name="teach")

    def _apply_rkc_gate(self, input_path: Path, output_path: Path) -> Dict[str, int]:
        rkc = ReflexiveKnowledgeCurriculum(
            enabled=self.spec.rkc_enabled,
            version=self.spec.rkc_version,
            min_quality=self.spec.rkc_min_quality,
            min_engineering_value=self.spec.rkc_min_engineering_value,
            min_curriculum_level=self.spec.rkc_min_curriculum_level,
            max_curriculum_level=self.spec.rkc_max_curriculum_level,
            require_human_review=self.spec.rkc_require_human_review,
            capture_decisions=self.spec.rkc_capture_decisions,
        )
        counts = {
            "total": 0,
            "include": 0,
            "exclude": 0,
            "review": 0,
        }
        with input_path.open("r", encoding="utf-8") as handle, output_path.open(
            "w", encoding="utf-8"
        ) as out:
            for idx, line in enumerate(handle, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                counts["total"] += 1
                unit_id = item.get("unit_id") or item.get("id") or f"{self.run_id}:{idx}"
                parts = [
                    str(item.get("instruction") or "").strip(),
                    str(item.get("input") or "").strip(),
                    str(item.get("output") or "").strip(),
                ]
                content = "\n".join([p for p in parts if p])
                if not content:
                    text = str(item.get("text") or "").strip()
                    if text:
                        content = text
                decision = rkc.evaluate_unit(
                    unit_id=str(unit_id),
                    content=content,
                    context={
                        "source": item.get("source"),
                        "language": item.get("language"),
                        "topic": item.get("topic"),
                        "difficulty": item.get("difficulty"),
                    },
                )
                item["rkc"] = decision.to_dict()
                label = decision.decision
                if label in counts:
                    counts[label] += 1
                if label == "exclude":
                    continue
                out.write(json.dumps(item, ensure_ascii=False) + "\n")
        return counts

    def _apply_teach_quality(self, input_path: Path, output_path: Path) -> Dict[str, Any]:
        stats: Dict[str, Any] = {
            "total": 0,
            "kept": 0,
            "dropped": {
                "missing_instruction": 0,
                "missing_input": 0,
                "missing_output": 0,
                "too_short_instruction": 0,
                "too_short_input": 0,
                "too_short_output": 0,
                "too_long_output": 0,
                "too_many_bullets": 0,
                "too_few_bullets": 0,
                "output_too_long_for_input": 0,
                "low_overlap": 0,
                "duplicate": 0,
            },
            "thresholds": {
                "min_instruction_chars": self.spec.teach_quality_min_instruction_chars,
                "min_input_chars": self.spec.teach_quality_min_input_chars,
                "min_output_chars": self.spec.teach_quality_min_output_chars,
                "max_output_chars": self.spec.teach_quality_max_output_chars,
                "min_bullets": self.spec.teach_quality_min_bullets,
                "max_bullets": self.spec.teach_quality_max_bullets,
                "min_overlap": self.spec.teach_quality_min_overlap,
                "max_output_ratio": self.spec.teach_quality_max_output_ratio,
                "dedup": self.spec.teach_quality_dedup,
            },
        }
        overlap_total = 0.0
        seen: set[str] = set()

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with input_path.open("r", encoding="utf-8") as handle, output_path.open(
            "w", encoding="utf-8"
        ) as out:
            for idx, line in enumerate(handle, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                stats["total"] += 1

                instruction = str(item.get("instruction") or "").strip()
                input_text = str(item.get("input") or "").strip()
                output_text = str(item.get("output") or "").strip()

                if not instruction:
                    stats["dropped"]["missing_instruction"] += 1
                    continue
                if not input_text:
                    stats["dropped"]["missing_input"] += 1
                    continue
                if not output_text:
                    stats["dropped"]["missing_output"] += 1
                    continue
                if len(instruction) < self.spec.teach_quality_min_instruction_chars:
                    stats["dropped"]["too_short_instruction"] += 1
                    continue
                if len(input_text) < self.spec.teach_quality_min_input_chars:
                    stats["dropped"]["too_short_input"] += 1
                    continue
                if len(output_text) < self.spec.teach_quality_min_output_chars:
                    stats["dropped"]["too_short_output"] += 1
                    continue
                if len(output_text) > self.spec.teach_quality_max_output_chars:
                    stats["dropped"]["too_long_output"] += 1
                    continue
                if (
                    self.spec.teach_quality_max_output_ratio > 0
                    and len(output_text)
                    > int(len(input_text) * self.spec.teach_quality_max_output_ratio)
                ):
                    stats["dropped"]["output_too_long_for_input"] += 1
                    continue

                bullet_count = self._count_bullets(output_text)
                if bullet_count < self.spec.teach_quality_min_bullets:
                    stats["dropped"]["too_few_bullets"] += 1
                    continue
                if self.spec.teach_quality_max_bullets and bullet_count > self.spec.teach_quality_max_bullets:
                    stats["dropped"]["too_many_bullets"] += 1
                    continue

                overlap = self._overlap_ratio(input_text, output_text)
                if overlap < self.spec.teach_quality_min_overlap:
                    stats["dropped"]["low_overlap"] += 1
                    continue

                if self.spec.teach_quality_dedup:
                    # The input is part of the teaching unit's meaning.  A
                    # fingerprint made only from instruction/output can drop
                    # distinct source excerpts that happen to elicit the same
                    # bullets.
                    fingerprint = self._fingerprint_unit(
                        instruction,
                        input_text,
                        output_text,
                    )
                    if fingerprint in seen:
                        stats["dropped"]["duplicate"] += 1
                        continue
                    seen.add(fingerprint)

                item["teach_quality"] = {
                    "overlap_ratio": round(overlap, 3),
                    "bullet_count": bullet_count,
                    "input_chars": len(input_text),
                    "output_chars": len(output_text),
                }
                out.write(json.dumps(item, ensure_ascii=False) + "\n")
                stats["kept"] += 1
                overlap_total += overlap

        if stats["kept"]:
            stats["overlap_avg"] = round(overlap_total / stats["kept"], 3)
        else:
            stats["overlap_avg"] = 0.0
        return stats

    def _apply_curriculum_order(self, input_path: Path, output_path: Path) -> Dict[str, Any]:
        entries: List[Dict[str, Any]] = []
        level_counts: Dict[int, int] = {}

        with input_path.open("r", encoding="utf-8") as handle:
            for idx, line in enumerate(handle, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                level = self._infer_curriculum_level(item)
                item["curriculum_level"] = level
                level_counts[level] = level_counts.get(level, 0) + 1
                item.setdefault("unit_id", self._resolve_unit_id(item, idx))
                entries.append(item)

        def sort_key(item: Dict[str, Any]) -> Tuple[int, float, float, int, str]:
            rkc = item.get("rkc") or {}
            try:
                engineering = float(rkc.get("engineering_value") or 0.0)
            except Exception:
                engineering = 0.0
            try:
                quality = float(rkc.get("quality") or 0.0)
            except Exception:
                quality = 0.0
            output_len = len(str(item.get("output") or ""))
            unit_id = str(item.get("unit_id") or "")
            return (item.get("curriculum_level", 0), -engineering, -quality, -output_len, unit_id)

        entries.sort(key=sort_key)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as out:
            for order, item in enumerate(entries, start=1):
                item["curriculum_order"] = order
                out.write(json.dumps(item, ensure_ascii=False) + "\n")

        index_path = self.workspace / "curriculum_index.json"
        index_payload = {
            "run_id": self.run_id,
            "created_at": _now_iso(),
            "total_units": len(entries),
            "levels": level_counts,
            "order": [str(item.get("unit_id") or "") for item in entries],
            "source": str(input_path),
            "output": str(output_path),
        }
        index_path.write_text(json.dumps(index_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        return {"total": len(entries), "levels": level_counts, "index_path": str(index_path)}

    @staticmethod
    def _count_bullets(text: str) -> int:
        count = 0
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith(("-", "*")):
                count += 1
        return count

    @staticmethod
    def _tokenize_text(text: str) -> List[str]:
        return re.findall(r"[A-Za-z0-9]{3,}", text.lower())

    def _overlap_ratio(self, input_text: str, output_text: str) -> float:
        output_tokens = self._tokenize_text(output_text)
        if not output_tokens:
            return 0.0
        input_tokens = set(self._tokenize_text(input_text))
        if not input_tokens:
            return 0.0
        overlap = sum(1 for token in output_tokens if token in input_tokens)
        return overlap / len(output_tokens)

    @staticmethod
    def _fingerprint_unit(instruction: str, input_text: str, output_text: str) -> str:
        normalized = re.sub(
            r"\s+",
            " ",
            f"{instruction}\n{input_text}\n{output_text}".strip().lower(),
        )
        return hashlib.sha1(normalized.encode("utf-8")).hexdigest()

    def _infer_curriculum_level(self, item: Dict[str, Any]) -> int:
        rkc_payload = item.get("rkc") or {}
        level = rkc_payload.get("curriculum_level")
        try:
            if level is not None:
                return int(level)
        except Exception:
            pass

        instruction = str(item.get("instruction") or "")
        input_text = str(item.get("input") or "")
        output_text = str(item.get("output") or "")
        combined = f"{instruction}\n{input_text}\n{output_text}"
        tokens = len(self._tokenize_text(combined))
        has_code = bool(re.search(r"```|\bdef\b|\bclass\b|\bimport\b|\{\}|=>", combined))

        level = 1
        if tokens > 200:
            level += 1
        if tokens > 500:
            level += 1
        if tokens > 900:
            level += 1
        if has_code:
            level += 1

        return max(self.spec.rkc_min_curriculum_level, min(self.spec.rkc_max_curriculum_level, level))

    def _resolve_unit_id(self, item: Dict[str, Any], idx: int) -> str:
        raw = item.get("unit_id") or item.get("id")
        if raw:
            return str(raw)
        return f"{self.run_id}:{idx}"

    # ------------------------------------------------------------------
    # Script helpers
    # ------------------------------------------------------------------

    def _script_path(self, name: str) -> Path:
        path = self.spec.curator_root / name
        if not path.exists():
            raise FileNotFoundError(f"Missing curator script: {path}")
        return path

    def _run_script(
        self,
        script: Path,
        *,
        extra_args: Optional[List[str]] = None,
        cwd: Optional[Path] = None,
        env: Optional[Dict[str, str]] = None,
        step_name: Optional[str] = None,
    ) -> None:
        python_exe = sys.executable
        if not python_exe or not Path(python_exe).exists():
            python_exe = shutil.which("python3") or shutil.which("python") or sys.executable
        cmd = [python_exe, str(script)]
        if extra_args:
            cmd.extend(extra_args)
        proc = subprocess.Popen(
            cmd,
            cwd=cwd or self.workspace,
            env=env,
        )
        while True:
            return_code = proc.poll()
            if return_code is not None:
                break
            if step_name and self._consume_skip_request(step_name):
                self._terminate_process(proc, step_name)
                raise SkipStep(step_name)
            time.sleep(0.5)
        if return_code != 0:
            raise subprocess.CalledProcessError(return_code, cmd)

    @staticmethod
    def _collect_cuda_lib_paths() -> List[str]:
        candidates: List[str] = []
        for base in site.getsitepackages() + [site.getusersitepackages()]:
            if not base:
                continue
            root = Path(base)
            for sub in (
                "nvidia/cudnn/lib",
                "nvidia/cublas/lib",
                "nvidia/cusolver/lib",
                "nvidia/cusparse/lib",
                "nvidia/cufft/lib",
                "nvidia/cuda_runtime/lib",
            ):
                path = root / sub
                if path.exists():
                    candidates.append(str(path))
        return candidates

    def _build_cuda_env(self) -> Optional[Dict[str, str]]:
        if self.spec.transcribe_device not in {"cuda", "auto"}:
            return None
        if self.spec.transcribe_engine not in {"auto", "faster-whisper"}:
            return None
        paths = self._collect_cuda_lib_paths()
        if not paths:
            return None
        env = os.environ.copy()
        existing = env.get("LD_LIBRARY_PATH", "")
        parts = [p for p in existing.split(":") if p]
        for path in reversed(paths):
            if path not in parts:
                parts.insert(0, path)
        env["LD_LIBRARY_PATH"] = ":".join(parts)
        return env

    def _ensure_cuda_libs(self) -> None:
        if self.spec.transcribe_device not in {"cuda", "auto"}:
            return
        if self.spec.transcribe_engine not in {"auto", "faster-whisper"}:
            return
        paths = self._collect_cuda_lib_paths()
        if not paths:
            return
        existing = os.environ.get("LD_LIBRARY_PATH", "")
        parts = [p for p in existing.split(":") if p]
        updated = False
        for path in reversed(paths):
            if path not in parts:
                parts.insert(0, path)
                updated = True
        if updated:
            os.environ["LD_LIBRARY_PATH"] = ":".join(parts)
        for path in paths:
            cudnn_root = Path(path)
            for candidate in cudnn_root.glob("libcudnn*.so.9"):
                try:
                    ctypes.CDLL(str(candidate))
                except OSError:
                    continue

    # ------------------------------------------------------------------
    # Transcribe helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_language_code(value: Optional[object]) -> str:
        if value is None:
            return ""
        if isinstance(value, list) and value:
            value = value[0]
        text = str(value).strip().lower()
        if not text:
            return ""
        return text.split("-")[0].split("_")[0]

    def _order_transcribe_input_by_language(self, input_path: Path) -> Path:
        order = list(self.spec.transcribe_language_order or self.spec.scan_languages or [])
        normalized: List[str] = []
        seen: set[str] = set()
        for item in order:
            lang = self._normalize_language_code(item)
            if not lang or lang in seen:
                continue
            seen.add(lang)
            normalized.append(lang)
        if not normalized or not input_path.exists() or not input_path.is_file():
            return input_path

        tmp_dir = self.workspace / "transcribe_language_order"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        temp_paths = {lang: tmp_dir / f"lang_{lang}.jsonl" for lang in normalized}
        other_path = tmp_dir / "lang_other.jsonl"
        counts = {lang: 0 for lang in normalized}
        counts["other"] = 0

        handles = {lang: path.open("w", encoding="utf-8") for lang, path in temp_paths.items()}
        other_handle = other_path.open("w", encoding="utf-8")
        try:
            with input_path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    raw = line.strip()
                    if not raw:
                        continue
                    try:
                        entry = json.loads(raw)
                    except Exception:
                        continue
                    lang = self._normalize_language_code(entry.get("language"))
                    if lang in handles:
                        handles[lang].write(raw + "\n")
                        counts[lang] += 1
                    else:
                        other_handle.write(raw + "\n")
                        counts["other"] += 1
        finally:
            for handle in handles.values():
                handle.close()
            other_handle.close()

        ordered_path = self.workspace / "transcribe_input_ordered.jsonl"
        with ordered_path.open("w", encoding="utf-8") as out:
            for lang in normalized:
                src = temp_paths[lang]
                if not src.exists():
                    continue
                with src.open("r", encoding="utf-8") as inp:
                    for line in inp:
                        out.write(line)
            if other_path.exists():
                with other_path.open("r", encoding="utf-8") as inp:
                    for line in inp:
                        out.write(line)

        shutil.rmtree(tmp_dir, ignore_errors=True)
        self.stats["transcribe_language_order"] = {
            "order": normalized,
            "counts": counts,
            "input": str(input_path),
            "output": str(ordered_path),
        }
        return ordered_path

    def _resolve_transcribe_input_path(self) -> Optional[Path]:
        input_path = self.workspace / "train_candidates.jsonl"
        if input_path.exists():
            return input_path
        fallback = self.workspace / "scan_index.jsonl"
        if self.spec.lite_mode and fallback.exists():
            return fallback
        return None

    def _is_large_transcribe_run(self, input_path: Optional[Path]) -> bool:
        if not input_path or not input_path.exists():
            return False
        threshold = int(self.spec.performance_large_run_threshold or 0)
        if threshold <= 0:
            return False
        return self._count_jsonl(input_path) >= threshold

    def _resolve_transcribe_output_mode(self, input_path: Optional[Path]) -> str:
        preset = (self.spec.performance_preset or "balanced").strip().lower()
        if preset == "max-performance":
            return "per-file"
        if preset == "auto" and self._is_large_transcribe_run(input_path):
            return "per-file"
        return "single"

    def _transcribed_output_dir(self) -> Path:
        return self.workspace / "transcribed_text"

    def _transcribed_output_file(self) -> Path:
        return self.workspace / "transcribed_text.jsonl"

    def _resolve_jsonl_output_mode(self, input_path: Optional[Path]) -> str:
        preset = (self.spec.performance_preset or "balanced").strip().lower()
        if preset == "max-performance":
            return "per-file"
        if preset == "auto" and self._is_large_transcribe_run(input_path):
            return "per-file"
        if input_path and input_path.is_dir():
            return "per-file"
        return "single"

    def _extracted_output_dir(self) -> Path:
        return self.workspace / "extracted_text"

    def _extracted_output_file(self) -> Path:
        return self.workspace / "extracted_text.jsonl"

    def _train_chunks_output_dir(self) -> Path:
        return self.workspace / "train_chunks"

    def _train_chunks_output_file(self) -> Path:
        return self.workspace / "train_chunks.jsonl"

    def _train_chunks_dedup_output_dir(self) -> Path:
        return self.workspace / "train_chunks_dedup"

    def _train_chunks_dedup_output_file(self) -> Path:
        return self.workspace / "train_chunks_dedup.jsonl"

    def _resolve_extracted_inputs(self) -> List[Path]:
        candidate = self.outputs.get("extracted_text")
        if candidate:
            path = Path(candidate)
            if path.is_dir():
                merged_path = self.workspace / "extracted_text_merged.jsonl"
                if merged_path.exists() and self._count_jsonl(merged_path) > 0:
                    return [merged_path]
                return sorted(path.glob("*.jsonl"))
            if path.exists():
                return [path]
        file_path = self._extracted_output_file()
        if file_path.exists():
            return [file_path]
        dir_path = self._extracted_output_dir()
        if dir_path.exists():
            merged_path = self.workspace / "extracted_text_merged.jsonl"
            if merged_path.exists() and self._count_jsonl(merged_path) > 0:
                return [merged_path]
            return sorted(dir_path.glob("*.jsonl"))
        return []

    def _merge_jsonl_dir(self, dir_path: Path, merge_name: str) -> Optional[Path]:
        parts = sorted(dir_path.glob("*.jsonl"))
        if not parts:
            return None
        merge_path = self.workspace / merge_name
        latest_part = max(part.stat().st_mtime for part in parts)
        if merge_path.exists() and merge_path.stat().st_mtime >= latest_part:
            return merge_path
        with merge_path.open("w", encoding="utf-8") as out:
            for part in parts:
                with part.open("r", encoding="utf-8") as handle:
                    for line in handle:
                        line = line.strip()
                        if not line:
                            continue
                        out.write(line + "\n")
        return merge_path

    def _mirror_parquet(self, source: Path, label: str) -> None:
        if not self.spec.parquet_mirror:
            return
        script = ROOT / "scripts" / "jsonl_to_parquet.py"
        if not script.exists():
            return
        output_root = self.spec.parquet_mirror_dir or (self.workspace / "parquet")
        output_root.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            output_path = output_root / label
        else:
            output_path = output_root / f"{label}.parquet"
        try:
            self._run_script(
                script,
                extra_args=["--input", str(source), "--output", str(output_path)],
                step_name=f"parquet_{label}",
            )
        except Exception as exc:
            self.stats.setdefault("parquet_mirror_errors", []).append(str(exc))

    def _transcribed_merge_path(self) -> Path:
        return self.workspace / "transcribed_text_merged.jsonl"

    def _resolve_transcribed_inputs(self) -> List[Path]:
        candidate = self.outputs.get("transcribed_text")
        if candidate:
            path = Path(candidate)
            if path.is_dir():
                return sorted(path.glob("*.jsonl"))
            if path.exists():
                return [path]
        file_path = self._transcribed_output_file()
        if file_path.exists():
            return [file_path]
        dir_path = self._transcribed_output_dir()
        if dir_path.exists():
            return sorted(dir_path.glob("*.jsonl"))
        return []

    def _merge_transcribed_dir(self, dir_path: Path) -> Optional[Path]:
        parts = sorted(dir_path.glob("*.jsonl"))
        if not parts:
            return None
        merge_path = self._transcribed_merge_path()
        latest_part = max(part.stat().st_mtime for part in parts)
        if merge_path.exists() and merge_path.stat().st_mtime >= latest_part:
            return merge_path
        with merge_path.open("w", encoding="utf-8") as out:
            for part in parts:
                with part.open("r", encoding="utf-8") as handle:
                    for line in handle:
                        line = line.strip()
                        if not line:
                            continue
                        out.write(line + "\n")
        return merge_path

    def _resolve_transcribed_dataset(self) -> Optional[Path]:
        candidate = self.outputs.get("transcribed_text")
        if candidate:
            path = Path(candidate)
            if path.is_dir():
                return self._merge_transcribed_dir(path)
            if path.exists():
                return path
        file_path = self._transcribed_output_file()
        if file_path.exists():
            return file_path
        dir_path = self._transcribed_output_dir()
        if dir_path.exists():
            return self._merge_transcribed_dir(dir_path)
        return None

    # ------------------------------------------------------------------
    # Search helpers
    # ------------------------------------------------------------------

    def _search_searxng(self, base_url: str, terms: List[str]) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        provider = SearxNGProvider(base_url)

        for term in terms:
            query = urllib.parse.urlencode({"q": term, "format": "json"})
            url = f"{base_url.rstrip('/')}/search?{query}"
            safe_url, reason = self.network_policy.check_url(
                url, context="search", action="network.search"
            )
            if not safe_url:
                raise ValueError(f"Blocked by network policy: {reason}")

            records = provider.search(
                [term],
                limit=OPENWEB_RESULT_LIMIT,
                policy=self.network_policy,
            )
            for record in records:
                results.append(
                    {
                        "query": term,
                        "title": record.title,
                        "url": record.url,
                        "content": record.metadata.get("content"),
                        "engine": record.metadata.get("engine") or record.source,
                        "score": record.score,
                    }
                )

        return results

    def _search_open_web(self, terms: List[str]) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for term in terms:
            query = urllib.parse.urlencode({"q": term})
            url = f"https://duckduckgo.com/html/?{query}"
            safe_url, reason = self.network_policy.check_url(
                url, context="search", action="network.search"
            )
            if not safe_url:
                raise ValueError(f"Blocked by network policy: {reason}")
            request = urllib.request.Request(
                safe_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            with open_network_url(request, timeout=15) as response:
                payload = response.read().decode("utf-8", errors="ignore")
            results.extend(self._parse_duckduckgo_results(payload, term, OPENWEB_RESULT_LIMIT))
        return results

    def _search_archie(self, terms: List[str]) -> List[Dict[str, Any]]:
        base_url = str(self.spec.archie_url or "").strip()
        max_results = max(1, int(self.spec.archie_max_results or 1))
        timeout = max(1, int(self.spec.archie_timeout or 20))
        cleaned_terms = [str(term).strip() for term in terms if str(term).strip()]
        if not cleaned_terms:
            return []

        results: List[Dict[str, Any]] = []
        seen_urls: set[str] = set()
        if not base_url:
            return self._search_ftp_auto(cleaned_terms)
        for term in cleaned_terms:
            if len(results) >= max_results:
                break
            query = urllib.parse.quote(term)
            if "{query}" in base_url:
                url = base_url.replace("{query}", query)
            else:
                sep = "&" if "?" in base_url else "?"
                url = f"{base_url}{sep}q={query}"
            safe_url, reason = self.network_policy.check_url(
                url, context="search", action="network.search"
            )
            if not safe_url:
                raise ValueError(f"Blocked by network policy: {reason}")
            request = urllib.request.Request(
                safe_url,
                headers={
                    "User-Agent": "ChappieSearch/1.0",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            with open_network_url(request, timeout=timeout) as response:
                payload = response.read().decode("utf-8", errors="ignore")
            for raw_url in re.findall(r"ftp://[^\s\"'<>]+", payload):
                if raw_url in seen_urls:
                    continue
                safe_result, _ = self.network_policy.check_url(
                    raw_url, context="search", action="network.search"
                )
                if not safe_result:
                    continue
                seen_urls.add(raw_url)
                results.append(
                    {
                        "query": term,
                        "title": raw_url,
                        "url": safe_result,
                        "content": "",
                        "engine": "archie",
                        "score": None,
                    }
                )
                if len(results) >= max_results:
                    break
        return results

    def _search_ftp_auto(self, terms: List[str]) -> List[Dict[str, Any]]:
        discovered = self._discover_ftp_hosts_via_web(terms, limit=20)
        fallback_hosts = self._resolve_seed_hosts(
            primary=self.spec.ftp_host,
            seeds=self.spec.ftp_seed_hosts,
            default_port=int(self.spec.ftp_port or 21),
        )
        hosts = discovered or fallback_hosts
        if not hosts:
            return []
        return self._search_ftp_with_hosts(terms, hosts)

    def _discover_ftp_hosts_via_web(
        self,
        terms: List[str],
        *,
        limit: int = 20,
    ) -> List[Tuple[str, int]]:
        search_terms = [f"ftp {term}".strip() for term in terms if term.strip()]
        if not search_terms:
            return []
        results = self._search_open_web(search_terms)
        hosts: List[str] = []
        seen: set[str] = set()
        for item in results:
            for value in (
                item.get("url") or "",
                item.get("title") or "",
                item.get("content") or "",
            ):
                for host in self._extract_ftp_hosts(str(value)):
                    if host in seen:
                        continue
                    seen.add(host)
                    hosts.append(host)
                    if len(hosts) >= limit:
                        break
            if len(hosts) >= limit:
                break
        return [(host, int(self.spec.ftp_port or 21)) for host in hosts]

    @staticmethod
    def _extract_ftp_hosts(text: str) -> List[str]:
        hosts: List[str] = []
        for raw_url in re.findall(r"ftp://[^\s\"'<>]+", text):
            parsed = urllib.parse.urlsplit(raw_url)
            if parsed.hostname:
                hosts.append(parsed.hostname.lower())
        for match in re.findall(r"\bftp\.[a-z0-9.-]+\b", text, flags=re.IGNORECASE):
            host = match.strip(".").lower()
            if host:
                hosts.append(host)
        return hosts

    def _search_ftp(self, terms: List[str]) -> List[Dict[str, Any]]:
        hosts = self._resolve_seed_hosts(
            primary=self.spec.ftp_host,
            seeds=self.spec.ftp_seed_hosts,
            default_port=int(self.spec.ftp_port or 21),
        )
        if not hosts:
            raise ValueError("Missing --ftp-host for search provider ftp.")
        return self._search_ftp_with_hosts(terms, hosts)

    def _search_ftp_with_hosts(
        self,
        terms: List[str],
        hosts: List[Tuple[str, int]],
    ) -> List[Dict[str, Any]]:
        base_dir = str(self.spec.ftp_base_dir or "/") or "/"
        if not base_dir.startswith("/"):
            base_dir = "/" + base_dir
        max_depth = max(0, int(self.spec.ftp_max_depth or 0))
        max_results = max(1, int(self.spec.ftp_max_results or 1))
        timeout = max(1, int(self.spec.ftp_timeout or 20))
        cleaned_terms = [str(term).strip() for term in terms if str(term).strip()]
        if not cleaned_terms:
            return []

        terms_lower = [term.lower() for term in cleaned_terms]
        results: List[Dict[str, Any]] = []

        def match_term(text: str) -> str:
            lowered = text.lower()
            for term in terms_lower:
                if term in lowered:
                    return term
            return ""

        def build_url(hostname: str, port_value: int, path: str) -> str:
            if not path.startswith("/"):
                path = "/" + path
            if port_value == 21:
                return f"ftp://{hostname}{path}"
            return f"ftp://{hostname}:{port_value}{path}"

        def list_dir(ftp: ftplib.FTP, path: str) -> Tuple[List[Tuple[str, Dict[str, str]]], bool]:
            try:
                entries = list(ftp.mlsd(path))
                return entries, True
            except Exception:
                try:
                    names = ftp.nlst(path)
                except Exception:
                    return [], False
                entries = [(name, {}) for name in names]
                return entries, False

        def is_dir(ftp: ftplib.FTP, path: str) -> bool:
            current = ftp.pwd()
            try:
                ftp.cwd(path)
                ftp.cwd(current)
                return True
            except Exception:
                return False

        def search_host(hostname: str, port_value: int, remaining: int) -> List[Dict[str, Any]]:
            policy_url = f"ftp://{hostname}:{port_value}{base_dir}"
            safe_url, reason = self.network_policy.check_url(
                policy_url, context="search", action="network.search"
            )
            if not safe_url:
                return []
            ftp = ftplib.FTP()
            host_results: List[Dict[str, Any]] = []
            try:
                ftp.encoding = "utf-8"
                ftp.connect(hostname, port_value, timeout=timeout)
                user = self.spec.ftp_user or "anonymous"
                password = self.spec.ftp_password or "anonymous@"
                ftp.login(user=user, passwd=password)

                queue: List[Tuple[str, int]] = [(base_dir, 0)]
                visited: set[str] = set()
                while queue and len(host_results) < remaining:
                    path, depth = queue.pop(0)
                    if path in visited:
                        continue
                    visited.add(path)
                    entries, typed = list_dir(ftp, path)
                    for name, facts in entries:
                        if len(host_results) >= remaining:
                            break
                        if name in {".", ".."}:
                            continue
                        child_path = name
                        if not child_path.startswith("/"):
                            path_prefix = path.strip("/")
                            if path_prefix and child_path.startswith(f"{path_prefix}/"):
                                child_path = f"/{child_path}"
                            elif path.endswith("/"):
                                child_path = f"{path}{name}"
                            else:
                                child_path = f"{path}/{name}"
                        entry_type = str(facts.get("type") or "").lower()
                        is_dir_entry = entry_type in {"dir", "cdir", "pdir"}
                        if not typed and not is_dir_entry:
                            is_dir_entry = is_dir(ftp, child_path)
                        if is_dir_entry and depth < max_depth:
                            queue.append((child_path, depth + 1))
                        matched = match_term(name) or match_term(child_path)
                        if not matched:
                            continue
                        url = build_url(hostname, port_value, child_path)
                        url, _ = self.network_policy.check_url(
                            url, context="search", action="network.search"
                        )
                        if not url:
                            continue
                        host_results.append(
                            {
                                "query": matched,
                                "title": name,
                                "url": url,
                                "content": "",
                                "engine": "ftp",
                                "score": None,
                            }
                        )
            finally:
                try:
                    ftp.quit()
                except Exception:
                    try:
                        ftp.close()
                    except Exception:
                        pass
            return host_results

        for hostname, port_value in hosts:
            if len(results) >= max_results:
                break
            remaining = max_results - len(results)
            results.extend(search_host(hostname, port_value, remaining))
        return results

    def _search_gopher(self, terms: List[str]) -> List[Dict[str, Any]]:
        hosts = self._resolve_seed_hosts(
            primary=self.spec.gopher_host,
            seeds=self.spec.gopher_seed_hosts,
            default_port=int(self.spec.gopher_port or 70),
        )
        if not hosts:
            raise ValueError("Missing --gopher-host for search provider gopher.")
        selector = str(self.spec.gopher_selector or "")
        timeout = max(1, int(self.spec.gopher_timeout or 20))
        max_results = max(1, int(self.spec.gopher_max_results or 1))
        cleaned_terms = [str(term).strip() for term in terms if str(term).strip()]
        if not cleaned_terms:
            return []

        results: List[Dict[str, Any]] = []

        def build_url(item_host: str, item_port: int, item_type: str, item_selector: str) -> str:
            selector_path = item_selector.lstrip("/")
            path = f"/{item_type}{selector_path}"
            if item_port == 70:
                return f"gopher://{item_host}{path}"
            return f"gopher://{item_host}:{item_port}{path}"

        for host, port in hosts:
            if len(results) >= max_results:
                break
            policy_url = f"gopher://{host}:{port}/"
            safe_url, reason = self.network_policy.check_url(
                policy_url, context="search", action="network.search"
            )
            if not safe_url:
                continue
            for term in cleaned_terms:
                if len(results) >= max_results:
                    break
                request = selector
                if term:
                    request = f"{selector}\t{term}" if selector else term
                try:
                    with socket.create_connection((host, port), timeout=timeout) as sock:
                        sock.settimeout(timeout)
                        sock.sendall((request + "\r\n").encode("utf-8", errors="ignore"))
                        chunks: List[bytes] = []
                        total = 0
                        while True:
                            data = sock.recv(4096)
                            if not data:
                                break
                            chunks.append(data)
                            total += len(data)
                            if total > 2 * 1024 * 1024:
                                break
                    payload = b"".join(chunks).decode("utf-8", errors="ignore")
                except (OSError, socket.timeout):
                    continue
                for raw_line in payload.splitlines():
                    line = raw_line.strip()
                    if not line:
                        continue
                    if line == ".":
                        break
                    item_type = line[0]
                    if item_type in {"i", "3"}:
                        continue
                    parts = line[1:].split("\t")
                    if len(parts) < 3:
                        continue
                    title = parts[0] or "gopher_item"
                    item_selector = parts[1]
                    item_host = parts[2]
                    if not item_host:
                        continue
                    try:
                        item_port = (
                            int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else port
                        )
                    except ValueError:
                        item_port = port
                    if term and term.lower() not in title.lower() and term.lower() not in item_selector.lower():
                        continue
                    url = build_url(item_host, item_port, item_type, item_selector)
                    url, _ = self.network_policy.check_url(
                        url, context="search", action="network.search"
                    )
                    if not url:
                        continue
                    results.append(
                        {
                            "query": term,
                            "title": title,
                            "url": url,
                            "content": "",
                            "engine": "gopher",
                            "score": None,
                        }
                    )
                    if len(results) >= max_results:
                        break
        return results

    def _search_veronica(self, terms: List[str]) -> List[Dict[str, Any]]:
        hosts = self._resolve_seed_hosts(
            primary=self.spec.veronica_host,
            seeds=self.spec.veronica_seed_hosts,
            default_port=int(self.spec.veronica_port or 70),
        )
        if not hosts:
            raise ValueError("Missing --veronica-host for search provider veronica.")
        selector = str(self.spec.veronica_selector or "")
        timeout = max(1, int(self.spec.veronica_timeout or 20))
        max_results = max(1, int(self.spec.veronica_max_results or 1))
        cleaned_terms = [str(term).strip() for term in terms if str(term).strip()]
        if not cleaned_terms:
            return []

        results: List[Dict[str, Any]] = []

        def build_url(item_host: str, item_port: int, item_type: str, item_selector: str) -> str:
            selector_path = item_selector.lstrip("/")
            path = f"/{item_type}{selector_path}"
            if item_port == 70:
                return f"gopher://{item_host}{path}"
            return f"gopher://{item_host}:{item_port}{path}"

        for host, port in hosts:
            if len(results) >= max_results:
                break
            policy_url = f"gopher://{host}:{port}/"
            safe_url, reason = self.network_policy.check_url(
                policy_url, context="search", action="network.search"
            )
            if not safe_url:
                continue
            for term in cleaned_terms:
                if len(results) >= max_results:
                    break
                request = selector
                if term:
                    request = f"{selector}\t{term}" if selector else term
                try:
                    with socket.create_connection((host, port), timeout=timeout) as sock:
                        sock.settimeout(timeout)
                        sock.sendall((request + "\r\n").encode("utf-8", errors="ignore"))
                        chunks: List[bytes] = []
                        total = 0
                        while True:
                            data = sock.recv(4096)
                            if not data:
                                break
                            chunks.append(data)
                            total += len(data)
                            if total > 2 * 1024 * 1024:
                                break
                    payload = b"".join(chunks).decode("utf-8", errors="ignore")
                except (OSError, socket.timeout):
                    continue
                for raw_line in payload.splitlines():
                    line = raw_line.strip()
                    if not line:
                        continue
                    if line == ".":
                        break
                    item_type = line[0]
                    if item_type in {"i", "3"}:
                        continue
                    parts = line[1:].split("\t")
                    if len(parts) < 3:
                        continue
                    title = parts[0] or "gopher_item"
                    item_selector = parts[1]
                    item_host = parts[2]
                    if not item_host:
                        continue
                    try:
                        item_port = (
                            int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else port
                        )
                    except ValueError:
                        item_port = port
                    if term and term.lower() not in title.lower() and term.lower() not in item_selector.lower():
                        continue
                    url = build_url(item_host, item_port, item_type, item_selector)
                    url, _ = self.network_policy.check_url(
                        url, context="search", action="network.search"
                    )
                    if not url:
                        continue
                    results.append(
                        {
                            "query": term,
                            "title": title,
                            "url": url,
                            "content": "",
                            "engine": "veronica",
                            "score": None,
                        }
                    )
                    if len(results) >= max_results:
                        break
        return results

    @staticmethod
    def _resolve_seed_hosts(
        *,
        primary: Optional[str],
        seeds: List[str],
        default_port: int,
    ) -> List[Tuple[str, int]]:
        raw_hosts: List[str] = []
        if primary:
            raw_hosts.append(primary)
        raw_hosts.extend(seeds or [])
        resolved: List[Tuple[str, int]] = []
        for raw in raw_hosts:
            text = str(raw or "").strip()
            if not text:
                continue
            host = text
            port = default_port
            if ":" in text and not text.startswith("["):
                candidate, suffix = text.rsplit(":", 1)
                if candidate and suffix.isdigit():
                    host = candidate
                    port = int(suffix)
            resolved.append((host, port))
        return resolved

    @staticmethod
    def _strip_html(text: str) -> str:
        cleaned = re.sub(r"<[^>]+>", "", text)
        return html.unescape(cleaned).strip()

    @staticmethod
    def _is_duckduckgo_ad_url(url: str) -> bool:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").lower()
        if not host.endswith("duckduckgo.com"):
            return False
        if parsed.path.startswith("/y.js"):
            return True
        query = urllib.parse.parse_qs(parsed.query)
        return any(key in query for key in ("ad_domain", "ad_provider", "ad_type", "click_metadata"))

    @staticmethod
    def _unwrap_duckduckgo_url(raw_url: str) -> str:
        parsed = urllib.parse.urlparse(raw_url)
        if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
            params = urllib.parse.parse_qs(parsed.query)
            candidate = params.get("uddg")
            if candidate:
                return urllib.parse.unquote(candidate[0])
        return raw_url

    def _parse_duckduckgo_results(
        self, payload: str, term: str, limit: int
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        blocks = re.findall(
            r'<div class="result__body[^"]*">.*?</div>\s*</div>',
            payload,
            flags=re.DOTALL,
        )
        for block in blocks:
            match = re.search(
                r'class="result__a[^"]*" href="([^"]+)"[^>]*>(.*?)</a>',
                block,
                flags=re.DOTALL,
            )
            if not match:
                continue
            raw_url = html.unescape(match.group(1))
            url = self._unwrap_duckduckgo_url(raw_url)
            url, _ = self.network_policy.check_url(url, context="search", action="network.search")
            if not url or self._is_duckduckgo_ad_url(url):
                continue
            title = self._strip_html(match.group(2))
            snippet_match = re.search(
                r'class="result__snippet[^"]*"[^>]*>(.*?)</',
                block,
                flags=re.DOTALL,
            )
            snippet = self._strip_html(snippet_match.group(1)) if snippet_match else ""
            results.append(
                {
                    "query": term,
                    "title": title,
                    "url": url,
                    "content": snippet,
                    "engine": "duckduckgo",
                    "score": None,
                }
            )
            if len(results) >= limit:
                break
        if results:
            return results

        for match in re.finditer(
            r'class="result__a[^"]*" href="([^"]+)"[^>]*>(.*?)</a>',
            payload,
            flags=re.DOTALL,
        ):
            raw_url = html.unescape(match.group(1))
            url = self._unwrap_duckduckgo_url(raw_url)
            url, _ = self.network_policy.check_url(url, context="search", action="network.search")
            if not url or self._is_duckduckgo_ad_url(url):
                continue
            title = self._strip_html(match.group(2))
            results.append(
                {
                    "query": term,
                    "title": title,
                    "url": url,
                    "content": "",
                    "engine": "duckduckgo",
                    "score": None,
                }
            )
            if len(results) >= limit:
                break
        return results

    def _search_qbittorrent(self, terms: List[str]) -> List[Dict[str, Any]]:
        opener = self._qb_login()
        results: List[Dict[str, Any]] = []

        for term in terms:
            payload = {
                "pattern": term,
                "plugins": self.spec.qb_plugins,
                "category": self.spec.qb_category,
            }
            data = urllib.parse.urlencode(payload).encode()
            start_url = f"{self.spec.qb_url.rstrip('/')}/api/v2/search/start"
            safe_start, reason = self.network_policy.check_url(
                start_url, context="qbittorrent_search", action="network.qbittorrent"
            )
            if not safe_start:
                raise ValueError(f"Blocked by network policy: {reason}")
            with opener.open(urllib.request.Request(safe_start, data=data, method="POST"), timeout=15) as resp:
                response = json.loads(resp.read().decode("utf-8"))

            search_id = response.get("id")
            if search_id is None:
                continue

            time.sleep(1)
            results_url = (
                f"{self.spec.qb_url.rstrip('/')}/api/v2/search/results"
                f"?id={search_id}&limit=100&offset=0"
            )
            safe_results, reason = self.network_policy.check_url(
                results_url, context="qbittorrent_search", action="network.qbittorrent"
            )
            if not safe_results:
                raise ValueError(f"Blocked by network policy: {reason}")
            with opener.open(safe_results, timeout=15) as resp:
                payload = json.loads(resp.read().decode("utf-8"))

            for item in payload.get("results", []):
                results.append(
                    {
                        "query": term,
                        "title": item.get("fileName"),
                        "url": item.get("fileUrl"),
                        "size": item.get("fileSize"),
                        "seeders": item.get("nbSeeders"),
                        "leechers": item.get("nbLeechers"),
                        "site": item.get("siteUrl"),
                        "engine": item.get("engineName"),
                    }
                )

            stop_url = f"{self.spec.qb_url.rstrip('/')}/api/v2/search/stop"
            stop_data = urllib.parse.urlencode({"id": search_id}).encode()
            safe_stop, reason = self.network_policy.check_url(
                stop_url, context="qbittorrent_search", action="network.qbittorrent"
            )
            if not safe_stop:
                raise ValueError(f"Blocked by network policy: {reason}")
            opener.open(urllib.request.Request(safe_stop, data=stop_data, method="POST"), timeout=10).close()

        return results

    def _search_qbittorrent_cli(self, terms: List[str]) -> List[Dict[str, Any]]:
        command_template = (self.spec.qb_cli_command or "").strip()
        if not command_template:
            if shutil.which("qbt"):
                command_template = "qbt search {term}"
        if not command_template:
            raise ValueError("qBittorrent CLI command missing (qb_cli_command).")

        results: List[Dict[str, Any]] = []
        timeout = int(self.spec.qb_cli_timeout or 30)
        for term in terms:
            command = self._render_qb_cli_command(command_template, term)
            try:
                proc = subprocess.run(
                    command,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired as exc:
                self._append_event(
                    {
                        "event": "search_warning",
                        "provider": "qbittorrent-cli",
                        "term": term,
                        "warning": "timeout",
                        "detail": str(exc),
                    }
                )
                continue
            if proc.returncode != 0:
                self._append_event(
                    {
                        "event": "search_warning",
                        "provider": "qbittorrent-cli",
                        "term": term,
                        "warning": "nonzero_exit",
                        "detail": (proc.stderr or "").strip(),
                    }
                )
                continue

            parsed = self._parse_qb_cli_output(proc.stdout, term)
            results.extend(parsed)
        return results

    @staticmethod
    def _render_qb_cli_command(template: str, term: str) -> List[str]:
        text = template
        if "{term}" in template:
            text = template.replace("{term}", term)
        else:
            text = f"{template} {term}"
        return [item for item in shlex.split(text) if item.strip()]

    def _parse_qb_cli_output(self, output: str, term: str) -> List[Dict[str, Any]]:
        text = (output or "").strip()
        if not text:
            return []
        payload = self._try_parse_json(text)
        items: List[Dict[str, Any]] = []
        if isinstance(payload, list):
            items = [item for item in payload if isinstance(item, dict)]
        elif isinstance(payload, dict):
            raw_items = payload.get("results") or payload.get("items") or []
            if isinstance(raw_items, list):
                items = [item for item in raw_items if isinstance(item, dict)]
        else:
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                item = self._try_parse_json(line)
                if isinstance(item, dict):
                    items.append(item)

        normalized: List[Dict[str, Any]] = []
        for item in items:
            record = self._normalize_qb_cli_result(item, term)
            if record:
                normalized.append(record)
        return normalized

    @staticmethod
    def _try_parse_json(text: str) -> Optional[Any]:
        try:
            return json.loads(text)
        except Exception:
            return None

    def _normalize_qb_cli_result(self, item: Dict[str, Any], term: str) -> Optional[Dict[str, Any]]:
        title = item.get("title") or item.get("name") or item.get("fileName")
        url = item.get("url") or item.get("link") or item.get("magnet") or item.get("fileUrl")
        if not title and not url:
            return None
        if url and isinstance(url, str) and url.startswith(("http://", "https://")):
            safe_url, reason = self.network_policy.check_url(
                url, context="qbittorrent_cli", action="network.qbittorrent"
            )
            if not safe_url:
                self._append_event(
                    {
                        "event": "search_warning",
                        "provider": "qbittorrent-cli",
                        "term": term,
                        "warning": "blocked_url",
                        "detail": reason or "blocked",
                    }
                )
                url = None
            else:
                url = safe_url
        return {
            "query": term,
            "title": title or "",
            "url": url,
            "size": item.get("size") or item.get("fileSize"),
            "seeders": item.get("seeders") or item.get("nbSeeders"),
            "leechers": item.get("leechers") or item.get("nbLeechers"),
            "site": item.get("site") or item.get("siteUrl"),
            "engine": item.get("engine") or item.get("engineName") or "qbittorrent-cli",
        }

    def _qb_login(self) -> urllib.request.OpenerDirector:
        if self._qb_opener is not None:
            return self._qb_opener

        if not self.spec.qb_url or not self.spec.qb_username or self.spec.qb_password is None:
            raise ValueError("qBittorrent credentials missing (qb_url/qb_username/qb_password).")

        jar = http.cookiejar.CookieJar()
        opener = build_network_opener(urllib.request.HTTPCookieProcessor(jar))
        payload = urllib.parse.urlencode(
            {"username": self.spec.qb_username, "password": self.spec.qb_password}
        ).encode()

        login_url = f"{self.spec.qb_url.rstrip('/')}/api/v2/auth/login"
        safe_login, reason = self.network_policy.check_url(
            login_url, context="qbittorrent_login", action="network.qbittorrent"
        )
        if not safe_login:
            raise ValueError(f"Blocked by network policy: {reason}")
        with opener.open(urllib.request.Request(safe_login, data=payload, method="POST"), timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="ignore").strip()
        if body != "Ok.":
            raise RuntimeError("qBittorrent login failed.")

        self._qb_opener = opener
        return opener

    # ------------------------------------------------------------------
    # Download helpers
    # ------------------------------------------------------------------

    def _download_http(self, url: str, dest_dir: Path) -> Dict[str, Any]:
        result = {"source": url, "status": "error"}
        safe_url, reason = self.network_policy.check_url(
            url, context="download", action="network.download"
        )
        if not safe_url:
            return {"source": url, "status": "skipped", "reason": reason or "unsafe_url"}
        if safe_url != url:
            result["normalized_url"] = safe_url
        cache_mode = str(self.spec.download_cache_mode or "off").lower()
        cache_dir = self._resolve_download_cache_dir(cache_mode)
        cache_key = self._cache_key(safe_url)
        same_cache_dir = False
        if cache_dir:
            cache_dir.mkdir(parents=True, exist_ok=True)
            try:
                same_cache_dir = cache_dir.resolve() == dest_dir.resolve()
            except Exception:
                same_cache_dir = False
            cache_hit = self._find_cache_entry(cache_dir, cache_key)
            if cache_hit and cache_hit.exists():
                if same_cache_dir:
                    target = cache_hit
                else:
                    target = self._unique_path(dest_dir, cache_hit.name)
                    self._link_or_copy(cache_hit, target)
                return {
                    "source": url,
                    "status": "cached",
                    "path": str(target),
                    "bytes": cache_hit.stat().st_size,
                    "cache_path": str(cache_hit),
                    "cache_hit": True,
                }
        try:
            request = urllib.request.Request(
                safe_url,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
                    ),
                    "Accept-Language": "en-US,en;q=0.9",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                },
            )
            with open_network_url(request, timeout=30) as response:
                final_url = response.geturl()
                safe_final, reason = self.network_policy.check_url(
                    final_url, context="download_redirect", action="network.download"
                )
                if not safe_final:
                    return {
                        "source": url,
                        "status": "skipped",
                        "reason": reason or "unsafe_redirect",
                        "redirect": final_url,
                    }
                max_bytes = self._effective_download_max_bytes()
                length = response.headers.get("Content-Length")
                over_limit = False
                if max_bytes and length and int(length) > max_bytes:
                    if cache_mode in {"off", "none"}:
                        return {
                            "source": url,
                            "status": "skipped",
                            "reason": "content_too_large",
                            "bytes": int(length),
                        }
                    over_limit = True

                filename = self._filename_from_url(
                    safe_final, response.headers.get("Content-Disposition")
                )
                primary_dir = cache_dir or dest_dir
                target = self._unique_path(primary_dir, filename)

                bytes_read = 0
                with target.open("wb") as handle:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        bytes_read += len(chunk)
                        if max_bytes and bytes_read > max_bytes and cache_mode in {"off", "none"}:
                            handle.close()
                            target.unlink(missing_ok=True)
                            return {
                                "source": url,
                                "status": "skipped",
                                "reason": "max_bytes_exceeded",
                                "bytes": bytes_read,
                            }
                        if max_bytes and bytes_read > max_bytes and cache_mode not in {"off", "none"}:
                            over_limit = True
                        handle.write(chunk)

            cache_write = False
            if cache_dir:
                cache_target = target
                if target.parent != cache_dir:
                    cache_target = self._unique_path(cache_dir, target.name)
                    self._link_or_copy(target, cache_target)
                self._write_cache_metadata(
                    cache_dir,
                    cache_key,
                    safe_final,
                    cache_target.name,
                    bytes_read,
                    response.headers.get("ETag"),
                    response.headers.get("Last-Modified"),
                )
                cache_write = True
            if cache_dir and target.parent == cache_dir and not same_cache_dir:
                final_target = self._unique_path(dest_dir, target.name)
                self._link_or_copy(target, final_target)
            else:
                final_target = target
            result.update(
                {
                    "status": "downloaded",
                    "path": str(final_target),
                    "bytes": bytes_read,
                    "cache_write": cache_write,
                }
            )
            if cache_dir:
                meta_path = self._cache_path_from_meta(cache_dir, cache_key)
                result["cache_path"] = str(meta_path or target)
            if over_limit:
                result["limit_exceeded"] = True
            return result
        except urllib.error.HTTPError as exc:
            if exc.code == 403:
                return {
                    "source": url,
                    "status": "skipped",
                    "reason": "http_forbidden",
                    "http_status": exc.code,
                }
            result["error"] = f"HTTP Error {exc.code}: {exc.reason}"
            return result
        except Exception as exc:
            result["error"] = str(exc)
            return result

    def _download_ftp(self, url: str, dest_dir: Path) -> Dict[str, Any]:
        result = {"source": url, "status": "error"}
        safe_url, reason = self.network_policy.check_url(
            url, context="download", action="network.download"
        )
        if not safe_url:
            return {"source": url, "status": "skipped", "reason": reason or "unsafe_url"}
        if safe_url != url:
            result["normalized_url"] = safe_url
        parsed = urllib.parse.urlsplit(safe_url)
        host = parsed.hostname
        if not host:
            return {"source": url, "status": "skipped", "reason": "missing_host"}
        port = parsed.port or 21
        path = parsed.path or ""
        if not path or path.endswith("/"):
            return {"source": url, "status": "skipped", "reason": "directory_url"}
        filename = self._filename_from_url(safe_url, None)
        target = self._unique_path(dest_dir, filename)
        max_bytes = self._effective_download_max_bytes()
        bytes_read = 0

        class _LimitReached(Exception):
            pass

        def write_chunk(chunk: bytes) -> None:
            nonlocal bytes_read
            bytes_read += len(chunk)
            if max_bytes and bytes_read > max_bytes:
                raise _LimitReached()
            handle.write(chunk)

        ftp = ftplib.FTP()
        try:
            ftp.encoding = "utf-8"
            ftp.connect(host, port, timeout=30)
            user = self.spec.ftp_user or "anonymous"
            password = self.spec.ftp_password or "anonymous@"
            ftp.login(user=user, passwd=password)
            try:
                size = ftp.size(path)
            except Exception:
                size = None
            if max_bytes and size and size > max_bytes:
                return {
                    "source": url,
                    "status": "skipped",
                    "reason": "content_too_large",
                    "bytes": int(size),
                }
            with target.open("wb") as handle:
                try:
                    ftp.retrbinary(f"RETR {path}", write_chunk, blocksize=1024 * 1024)
                except _LimitReached:
                    handle.close()
                    target.unlink(missing_ok=True)
                    return {
                        "source": url,
                        "status": "skipped",
                        "reason": "max_bytes_exceeded",
                        "bytes": bytes_read,
                    }
            result.update(
                {
                    "status": "downloaded",
                    "path": str(target),
                    "bytes": bytes_read,
                }
            )
            return result
        except Exception as exc:
            if target.exists():
                try:
                    target.unlink()
                except Exception:
                    pass
            return {"source": url, "status": "error", "reason": str(exc)}
        finally:
            try:
                ftp.quit()
            except Exception:
                try:
                    ftp.close()
                except Exception:
                    pass

    def _resolve_download_cache_dir(self, cache_mode: str) -> Optional[Path]:
        if cache_mode in {"", "off", "none"}:
            return None
        if self.spec.download_cache_dir:
            return self.spec.download_cache_dir.expanduser()
        return Path("storage") / "cache" / "http"

    @staticmethod
    def _cache_key(url: str) -> str:
        return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def _cache_meta_path(cache_dir: Path, cache_key: str) -> Path:
        return cache_dir / f"{cache_key}.json"

    def _cache_path_from_meta(self, cache_dir: Path, cache_key: str) -> Optional[Path]:
        meta_path = self._cache_meta_path(cache_dir, cache_key)
        if not meta_path.exists():
            return None
        try:
            payload = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            return None
        filename = str(payload.get("filename") or "").strip()
        if not filename:
            return None
        path = cache_dir / filename
        return path if path.exists() else None

    def _find_cache_entry(self, cache_dir: Path, cache_key: str) -> Optional[Path]:
        meta_path = self._cache_path_from_meta(cache_dir, cache_key)
        if meta_path and meta_path.exists():
            return meta_path
        prefix = f"{cache_key}_"
        for entry in cache_dir.glob(f"{prefix}*"):
            if entry.is_file():
                return entry
        return None

    def _write_cache_metadata(
        self,
        cache_dir: Path,
        cache_key: str,
        url: str,
        filename: str,
        bytes_read: int,
        etag: Optional[str],
        last_modified: Optional[str],
    ) -> None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "url": url,
            "filename": filename,
            "bytes": bytes_read,
            "etag": etag,
            "last_modified": last_modified,
            "cached_at": _now_iso(),
        }
        meta_path = self._cache_meta_path(cache_dir, cache_key)
        meta_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")

    @staticmethod
    def _link_or_copy(source: Path, dest: Path) -> None:
        try:
            os.link(source, dest)
        except OSError:
            shutil.copy2(source, dest)

    def _enqueue_torrent(self, magnet: str, dest_dir: Path) -> Dict[str, Any]:
        if not self.spec.allow_torrents:
            return {"source": magnet, "status": "skipped", "reason": "torrents_not_allowed"}
        backend = resolve_backend(self.spec.download_backend)
        if backend == "transmission" and self.spec.transmission_host:
            host = self.spec.transmission_host
            port = self.spec.transmission_port or 9091
            safe_url, reason = self.network_policy.check_url(
                f"http://{host}:{port}",
                context="transmission_rpc",
                action="network.transmission_rpc",
            )
            if not safe_url:
                return {
                    "source": magnet,
                    "status": "skipped",
                    "reason": reason or "blocked_by_policy",
                }
        if backend:
            max_bytes = self._effective_download_max_bytes()
            return enqueue_magnet(
                magnet,
                dest_dir,
                backend=backend,
                wait=self.spec.download_wait,
                max_bytes=max_bytes,
                seed_enabled=self.spec.download_seed,
                seed_ratio=self.spec.download_seed_ratio,
                seed_time_min=self.spec.download_seed_time_min,
                upload_kbps=self.spec.download_upload_kbps,
                transmission_host=self.spec.transmission_host,
                transmission_port=self.spec.transmission_port,
                transmission_user=self.spec.transmission_user,
                transmission_pass=self.spec.transmission_pass,
            )
        if not self.spec.qb_url:
            return {
                "source": magnet,
                "status": "skipped",
                "reason": "qb_url_missing",
            }

        opener = self._qb_login()
        payload = {"urls": magnet}
        target_dir = self.spec.qb_download_dir or dest_dir
        if target_dir:
            payload["savepath"] = str(target_dir)
        data = urllib.parse.urlencode(payload).encode()

        add_url = f"{self.spec.qb_url.rstrip('/')}/api/v2/torrents/add"
        safe_add, reason = self.network_policy.check_url(
            add_url, context="qbittorrent_add", action="network.qbittorrent"
        )
        if not safe_add:
            return {
                "source": magnet,
                "status": "skipped",
                "reason": reason or "blocked_by_policy",
            }
        with opener.open(urllib.request.Request(safe_add, data=data, method="POST"), timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="ignore").strip()

        status = "queued" if body == "Ok." else "error"
        return {"source": magnet, "status": status, "response": body, "backend": "qbittorrent"}

    def _write_download_manifest(self, manifest: Dict[str, Any]) -> None:
        out_path = self.workspace / "download_manifest.json"
        with out_path.open("w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
        self.outputs["download_manifest"] = str(out_path)

    # ------------------------------------------------------------------
    # Scan helpers
    # ------------------------------------------------------------------

    def _resolve_inbox_dir(self) -> Optional[Path]:
        if not self.spec.inbox_dir:
            return None
        inbox = self.spec.inbox_dir.expanduser().resolve()
        inbox.mkdir(parents=True, exist_ok=True)
        return inbox

    @staticmethod
    def _load_scan_language_map(raw: Optional[str]) -> Dict[str, List[str]]:
        if not raw:
            return {}
        path = Path(raw)
        payload = raw
        if path.exists():
            payload = path.read_text(encoding="utf-8")
        try:
            data = json.loads(payload)
        except Exception as exc:
            raise ValueError("scan_language_map must be valid JSON or a JSON file path.") from exc
        if not isinstance(data, dict):
            raise ValueError("scan_language_map must be a JSON object.")
        mapping: Dict[str, List[str]] = {}
        for lang, patterns in data.items():
            lang_key = str(lang).strip().lower()
            if not lang_key:
                continue
            if isinstance(patterns, str):
                entries = [patterns]
            elif isinstance(patterns, list):
                entries = [str(item) for item in patterns]
            else:
                continue
            normalized = [item.strip().lower() for item in entries if str(item).strip()]
            if normalized:
                mapping[lang_key] = normalized
        return mapping

    def _resolve_scan_language(self, path: Path) -> Optional[str]:
        if not self._scan_language_map:
            return None
        parts = [part.lower() for part in path.parent.parts if part not in {"", os.sep}]
        tokens = [path.name.lower(), path.stem.lower()] + list(reversed(parts))
        tokens.append(str(path).lower())
        for token in tokens:
            for lang, patterns in self._scan_language_map.items():
                for pattern in patterns:
                    if fnmatch.fnmatch(token, pattern):
                        return lang
        return None

    def _write_scan_index(self, roots: Iterable[Path], out_path: Path) -> int:
        seen: set[str] = set()
        count = 0
        filtered = 0
        language_counts: Dict[str, int] = {}
        unknown = 0
        with out_path.open("w", encoding="utf-8") as handle:
            for entry in self._scan_roots(roots):
                self._raise_if_skip_requested("scan")
                key = entry.get("path", "")
                if not key or key in seen:
                    continue
                language = entry.get("language")
                if self._scan_language_filter:
                    if language:
                        if str(language).lower() not in self._scan_language_filter:
                            filtered += 1
                            continue
                    elif not self.spec.scan_language_include_unknown:
                        filtered += 1
                        continue
                seen.add(key)
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
                count += 1
                if language:
                    lang_key = str(language).strip().lower()
                    if lang_key:
                        language_counts[lang_key] = language_counts.get(lang_key, 0) + 1
                else:
                    unknown += 1
        if self._scan_language_map or self._scan_language_filter:
            self.stats["scan_language"] = {
                "mapped": bool(self._scan_language_map),
                "filter": sorted(self._scan_language_filter),
                "include_unknown": bool(self.spec.scan_language_include_unknown),
                "counts": dict(sorted(language_counts.items(), key=lambda x: x[1], reverse=True)),
                "unknown": unknown,
                "filtered": filtered,
            }
        return count

    def _scan_roots(self, roots: Iterable[Path]) -> Iterable[Dict[str, Any]]:
        for root in roots:
            if root.is_file():
                yield self._file_entry(root)
                continue
            if not root.is_dir():
                continue

            for dirpath, dirnames, filenames in os.walk(root):
                dirpath = Path(dirpath)
                dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIR_NAMES]
                for name in filenames:
                    full_path = dirpath / name
                    yield self._file_entry(full_path)

    def _file_entry(self, path: Path) -> Dict[str, Any]:
        path = path.resolve()
        try:
            stat = path.stat()
            size = stat.st_size
        except Exception:
            size = 0
        entry = {
            "path": str(path),
            "name": path.name,
            "extension": path.suffix.lower().lstrip("."),
            "size": size,
        }
        language = self._resolve_scan_language(path)
        if language:
            entry["language"] = language
            entry["language_source"] = "folder"
        return entry

    def _has_scan_filters(self) -> bool:
        return bool(
            self.spec.allow_patterns
            or self.spec.deny_patterns
            or self.spec.allowlist_file
            or self.spec.denylist_file
        )

    def _filter_scan_index(self, raw_path: Path, out_path: Path) -> Dict[str, Any]:
        allow_patterns = self._load_filter_patterns(self.spec.allow_patterns, self.spec.allowlist_file)
        deny_patterns = self._load_filter_patterns(self.spec.deny_patterns, self.spec.denylist_file)
        report_path = self.workspace / "scan_filter_report.json"

        total = 0
        kept = 0
        dropped_allow = 0
        dropped_deny = 0

        with out_path.open("w", encoding="utf-8") as out:
            with raw_path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    self._raise_if_skip_requested("scan")
                    line = line.strip()
                    if not line:
                        continue
                    total += 1
                    try:
                        entry = json.loads(line)
                    except Exception:
                        continue
                    path = entry.get("path") or ""
                    name = entry.get("name") or ""
                    if allow_patterns and not self._matches_pattern(path, name, allow_patterns):
                        dropped_allow += 1
                        continue
                    if deny_patterns and self._matches_pattern(path, name, deny_patterns):
                        dropped_deny += 1
                        continue
                    out.write(json.dumps(entry, ensure_ascii=False) + "\n")
                    kept += 1

        report = {
            "total": total,
            "kept": kept,
            "dropped_allow": dropped_allow,
            "dropped_deny": dropped_deny,
            "allow_patterns": allow_patterns,
            "deny_patterns": deny_patterns,
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        report["report_path"] = str(report_path)
        return report

    @staticmethod
    def _load_filter_patterns(patterns: List[str], path: Optional[Path]) -> List[str]:
        collected = [p.strip() for p in patterns if p.strip()]
        if path and path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                collected.append(line)
        return collected

    @staticmethod
    def _matches_pattern(path: str, name: str, patterns: List[str]) -> bool:
        for pattern in patterns:
            if pattern == path or pattern == name:
                return True
            if fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(name, pattern):
                return True
        return False

    def _build_dataset_manifest(self, scan_path: Path) -> Dict[str, Any]:
        by_extension: Dict[str, int] = {}
        files: List[Dict[str, Any]] = []
        total_bytes = 0
        file_count = 0

        download_manifest = self.workspace / "download_manifest.json"
        download_payload = None
        if download_manifest.exists():
            try:
                download_payload = json.loads(download_manifest.read_text(encoding="utf-8"))
            except Exception:
                download_payload = None

        with scan_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except Exception:
                    continue
                path = entry.get("path")
                size = int(entry.get("size") or 0)
                ext = (entry.get("extension") or "").lower()
                total_bytes += size
                file_count += 1
                by_extension[ext] = by_extension.get(ext, 0) + 1

                record = {
                    "path": path,
                    "size": size,
                    "extension": ext,
                }
                if path and size <= self.spec.manifest_hash_limit_bytes:
                    record["sha256"] = self._hash_file(Path(path))
                else:
                    record["sha256"] = None
                    record["hash_skipped"] = True
                files.append(record)

        return {
            "run_id": self.run_id,
            "task": self.spec.task,
            "created_at": self.created_at,
            "sources": self.spec.sources,
            "search_terms": self.spec.search_terms,
            "license_notes": self.spec.license_notes,
            "file_count": file_count,
            "total_bytes": total_bytes,
            "by_extension": dict(sorted(by_extension.items())),
            "scan_index": str(scan_path),
            "download_manifest": str(download_manifest) if download_manifest.exists() else None,
            "download": download_payload,
            "files": files,
        }

    @staticmethod
    def _hash_file(path: Path) -> str:
        import hashlib

        h = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    # ------------------------------------------------------------------
    # Utility helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _is_http_url(value: str) -> bool:
        parsed = urllib.parse.urlparse(value)
        return parsed.scheme in {"http", "https"}

    @staticmethod
    def _is_ftp_url(value: str) -> bool:
        parsed = urllib.parse.urlparse(value)
        return parsed.scheme == "ftp"

    @staticmethod
    def _is_magnet(value: str) -> bool:
        return value.startswith("magnet:")

    @staticmethod
    def _filename_from_url(url: str, content_disposition: Optional[str]) -> str:
        if content_disposition:
            parts = content_disposition.split("filename=")
            if len(parts) > 1:
                candidate = parts[1].strip().strip('"')
                if candidate:
                    return DataCurationPipeline._sanitize_filename(candidate)
        name = Path(urllib.parse.urlparse(url).path).name
        if not name:
            name = "downloaded_file"
        return DataCurationPipeline._sanitize_filename(name)

    @staticmethod
    def _sanitize_filename(name: str) -> str:
        safe = []
        for char in name:
            if char.isalnum() or char in {".", "-", "_"}:
                safe.append(char)
            else:
                safe.append("_")
        cleaned = "".join(safe).strip("_")
        return cleaned or "downloaded_file"

    @staticmethod
    def _unique_path(dest_dir: Path, filename: str) -> Path:
        candidate = dest_dir / filename
        if not candidate.exists():
            return candidate

        stem = candidate.stem
        suffix = candidate.suffix
        for idx in range(1, 1000):
            next_name = f"{stem}_{idx}{suffix}"
            candidate = dest_dir / next_name
            if not candidate.exists():
                return candidate
        raise RuntimeError("Unable to create unique filename after 1000 attempts.")

    def _resolve_training_dataset(self) -> Optional[Path]:
        if self.spec.training_dataset:
            path = Path(self.spec.training_dataset)
            if path.is_absolute():
                return path
            # A relative path may point either at a dataset produced inside
            # this run or at a user-supplied fixture/source from the project
            # or current working directory.  Preserve the historical
            # workspace-first behavior while making the CLI usable with
            # documented relative project paths as well.
            candidates = (
                self.workspace / path,
                ROOT / path,
                Path.cwd() / path,
            )
            for candidate in candidates:
                if candidate.exists():
                    return candidate
            return self.workspace / path

        candidates = [
            (self.workspace / "training_mistral_instruct.jsonl", "training_mistral_instruct.jsonl"),
            (self.workspace / "quality_filtered.jsonl", "quality_filtered_merged.jsonl"),
            (self.workspace / "training_ready_units.jsonl", "training_ready_units.jsonl"),
            (self._train_chunks_dedup_output_dir(), "train_chunks_dedup_merged.jsonl"),
            (self._train_chunks_dedup_output_file(), "train_chunks_dedup_merged.jsonl"),
        ]
        transcribed = self._resolve_transcribed_dataset()
        if transcribed:
            candidates.append((transcribed, transcribed.name))
        for path, merge_name in candidates:
            if not path.exists():
                continue
            if path.is_dir():
                merged = self._merge_jsonl_dir(path, merge_name)
                if merged:
                    return merged
                continue
            return path
        return None

    def _materialize_training_dataset(self, path: Path) -> Path:
        """Return a dataset that cannot contain quality-gated review rows.

        ``quality_gate.py`` intentionally keeps review rows in its output so
        they can be inspected. Training is a stricter contract: when the
        quality fields are present, only explicit ``accepted`` rows with
        verified provenance may proceed. This also protects custom training
        scripts that do not implement the contract themselves.
        """
        if not path.is_file():
            return path
        has_quality_contract = False
        invalid_lines = 0
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                if not raw.strip():
                    continue
                try:
                    row = json.loads(raw)
                except json.JSONDecodeError:
                    invalid_lines += 1
                    continue
                if not isinstance(row, dict):
                    invalid_lines += 1
                    continue
                has_quality_contract = has_quality_contract or "quality_status" in row
        if invalid_lines:
            raise RuntimeError(
                f"Training dataset contains {invalid_lines} invalid JSON/object records: {path}"
            )
        if not has_quality_contract:
            return path

        output_path = self.workspace / "training_accepted.jsonl"
        kept = 0
        dropped = 0
        with path.open("r", encoding="utf-8", errors="replace") as source, output_path.open(
            "w", encoding="utf-8"
        ) as target:
            for raw in source:
                if not raw.strip():
                    continue
                row = json.loads(raw)
                accepted = (
                    isinstance(row, dict)
                    and row.get("quality_status") == "accepted"
                    and row.get("provenance_status", "verified") != "review"
                    and row.get("decision") not in {"drop", "reject", "rejected"}
                )
                if accepted:
                    target.write(json.dumps(row, ensure_ascii=False) + "\n")
                    kept += 1
                else:
                    dropped += 1
        self.stats["training_dataset_gate"] = {
            "input": str(path),
            "output": str(output_path),
            "input_records": kept + dropped,
            "accepted_records": kept,
            "review_or_rejected_records_dropped": dropped,
            "status": "accepted_only",
        }
        if kept == 0:
            raise RuntimeError(
                "Training dataset contains no quality-gated accepted records; "
                "review/rejected records remain blocked."
            )
        return output_path

    def _resolve_quality_input(self) -> Path:
        candidates = [
            (self.workspace / "training_ready_units.jsonl", "training_ready_units.jsonl"),
            (self._train_chunks_dedup_output_dir(), "train_chunks_dedup_merged.jsonl"),
            (self._train_chunks_dedup_output_file(), "train_chunks_dedup_merged.jsonl"),
            (self._train_chunks_output_dir(), "train_chunks_merged.jsonl"),
            (self._train_chunks_output_file(), "train_chunks_merged.jsonl"),
        ]
        transcribed = self._resolve_transcribed_dataset()
        if transcribed:
            candidates.append((transcribed, transcribed.name))
        for path, merge_name in candidates:
            if not path.exists():
                continue
            if path.is_dir():
                merged = self._merge_jsonl_dir(path, merge_name)
                if merged:
                    return merged
                continue
            return path
        raise FileNotFoundError("No input found for quality gating.")

    def _compute_eval_report(self, path: Path, max_records: int) -> Dict[str, Any]:
        total = 0
        text_records = 0
        total_chars = 0
        total_tokens = 0
        min_chars = None
        max_chars = None
        limited = False
        language_counts: Dict[str, int] = {}

        detect_lang = None
        try:
            from langdetect import detect  # type: ignore

            detect_lang = detect
        except Exception:
            detect_lang = None

        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                self._raise_if_skip_requested("evaluate")
                if max_records and total >= max_records:
                    limited = True
                    break
                line = line.strip()
                if not line:
                    continue
                total += 1
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                text = self._extract_eval_text(item)
                if not text:
                    continue
                text_records += 1
                length = len(text)
                tokens = len(text.split())
                total_chars += length
                total_tokens += tokens
                if min_chars is None or length < min_chars:
                    min_chars = length
                if max_chars is None or length > max_chars:
                    max_chars = length
                if detect_lang:
                    try:
                        lang = detect_lang(text)
                    except Exception:
                        lang = "unknown"
                    language_counts[lang] = language_counts.get(lang, 0) + 1

        avg_chars = total_chars / text_records if text_records else 0
        avg_tokens = total_tokens / text_records if text_records else 0

        return {
            "dataset_path": str(path),
            "records": total,
            "text_records": text_records,
            "avg_chars": avg_chars,
            "avg_tokens": avg_tokens,
            "min_chars": min_chars,
            "max_chars": max_chars,
            "language_counts": dict(sorted(language_counts.items(), key=lambda x: x[1], reverse=True)),
            "langdetect_available": bool(detect_lang),
            "sample_limit": max_records,
            "limited": limited,
        }

    @staticmethod
    def _extract_eval_text(item: Dict[str, Any]) -> str:
        for key in ("text", "content", "input"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        instruction = item.get("instruction")
        output = item.get("output")
        if isinstance(instruction, str) and isinstance(output, str):
            joined = f"{instruction}\n{output}".strip()
            return joined if joined else ""
        return ""

    def _skip_reason(self, step: str) -> Optional[str]:
        if not self.spec.resume:
            return None
        expected = self._expected_outputs(step)
        if not expected:
            return None
        if all(self._path_exists(path) for path in expected):
            if not self._resume_outputs_valid(step):
                return None
            if step in self.steps_run:
                return "resume_outputs_present"
            return "outputs_present"
        return None

    def _resume_outputs_valid(self, step: str) -> bool:
        """Apply content-level checks to the resume-sensitive step markers."""
        if step == "ingest_units":
            return self._ingest_marker_valid()

        if step != "export_ready":
            return True

        canonical = self.workspace / "training_ready_units.jsonl"
        if not canonical.exists() or self._count_jsonl(canonical) <= 0:
            return False

        external_script = self.spec.curator_root / "export_training_ready_units.py"
        if self.spec.lite_mode or not external_script.exists():
            return True

        prefix = canonical.with_suffix("")
        accepted = prefix.with_name(f"{prefix.name}.accepted.jsonl")
        report_path = prefix.with_name(f"{prefix.name}.quality-report.json")
        if not accepted.exists() or not report_path.exists():
            return False
        accepted_count = self._count_jsonl(accepted)
        if accepted_count <= 0 or accepted_count != self._count_jsonl(canonical):
            return False
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        counts = report.get("counts") if isinstance(report, dict) else None
        try:
            reported_accepted = int(counts.get("accepted", -1)) if isinstance(counts, dict) else -1
        except (TypeError, ValueError):
            return False
        if reported_accepted != accepted_count:
            return False
        current_db = self.workspace / "data_curator.db"
        recorded_hash = report.get("input_db_sha256") if isinstance(report, dict) else None
        if not current_db.exists() or not isinstance(recorded_hash, str):
            return False
        return recorded_hash == self._hash_file(current_db)

    def _expected_outputs(self, step: str) -> List[Path]:
        if step == "transcribe":
            input_path = self._resolve_transcribe_input_path()
            marker = self._transcribe_marker_path()
            candidate = self.outputs.get("transcribed_text")
            if candidate:
                path = Path(candidate)
                if self._path_exists(path):
                    return [path, marker]
            output_dir = self._transcribed_output_dir()
            output_file = self._transcribed_output_file()
            if self._path_exists(output_dir):
                return [output_dir, marker]
            if self._path_exists(output_file):
                return [output_file, marker]
            mode = self._resolve_transcribe_output_mode(input_path)
            if mode == "per-file":
                return [output_dir, marker]
            return [output_file, marker]
        if step == "extract":
            candidate = self.outputs.get("extracted_text")
            if candidate:
                path = Path(candidate)
                if self._path_exists(path):
                    return [path, self._extract_marker_path()]
            output_dir = self._extracted_output_dir()
            output_file = self._extracted_output_file()
            if self._path_exists(output_dir):
                return [output_dir, self._extract_marker_path()]
            if self._path_exists(output_file):
                return [output_file, self._extract_marker_path()]
            input_path = self.workspace / "train_candidates.jsonl"
            mode = self._resolve_jsonl_output_mode(input_path)
            if mode == "per-file":
                return [output_dir, self._extract_marker_path()]
            return [output_file, self._extract_marker_path()]
        if step == "chunk":
            candidate = self.outputs.get("train_chunks")
            if candidate:
                path = Path(candidate)
                if self._path_exists(path):
                    return [path, self._chunk_marker_path()]
            output_dir = self._train_chunks_output_dir()
            output_file = self._train_chunks_output_file()
            if self._path_exists(output_dir):
                return [output_dir, self._chunk_marker_path()]
            if self._path_exists(output_file):
                return [output_file, self._chunk_marker_path()]
            input_path = Path(self.outputs.get("extracted_text", str(self._extracted_output_file())))
            mode = self._resolve_jsonl_output_mode(input_path)
            if mode == "per-file":
                return [output_dir, self._chunk_marker_path()]
            return [output_file, self._chunk_marker_path()]
        if step == "dedup":
            candidate = self.outputs.get("train_chunks_dedup")
            if candidate:
                path = Path(candidate)
                if self._path_exists(path):
                    return [path, self._dedup_marker_path()]
            output_dir = self._train_chunks_dedup_output_dir()
            output_file = self._train_chunks_dedup_output_file()
            if self._path_exists(output_dir):
                return [output_dir, self._dedup_marker_path()]
            if self._path_exists(output_file):
                return [output_file, self._dedup_marker_path()]
            input_path = Path(self.outputs.get("train_chunks", str(self._train_chunks_output_file())))
            mode = self._resolve_jsonl_output_mode(input_path)
            if mode == "per-file":
                return [output_dir, self._dedup_marker_path()]
            return [output_file, self._dedup_marker_path()]
        mapping = {
            "search": [self.workspace / "search_results.json"],
            "download": [self.workspace / "download_manifest.json"],
            "scan": [self.workspace / "scan_index.jsonl"],
            "manifest": [self.workspace / "dataset_manifest.json"],
            "classify": [self.workspace / "classified.jsonl"],
            "verify": [self.workspace / "classified_verified.jsonl"],
            "build": [self.workspace / "train_candidates.jsonl", self._build_marker_path()],
            "init_db": [self.workspace / "data_curator.db"],
            "ingest_units": [self.workspace / "data_curator.db", self._ingest_marker_path()],
            "export_ready": [self.workspace / "training_ready_units.jsonl"],
            "quality": [
                self.workspace / "quality_filtered.jsonl",
                self.workspace / "quality_report.json",
            ],
            "evaluate": [self.workspace / "eval_report.json"],
            "wrap": [self.workspace / "training_mistral_instruct.jsonl"],
            "train": [self._resolve_training_output_dir()],
        }
        if step == "export_ready" and not self.spec.lite_mode:
            external_script = self.spec.curator_root / "export_training_ready_units.py"
            if external_script.exists():
                prefix = self.workspace / "training_ready_units"
                mapping["export_ready"].extend(
                    [
                        prefix.with_name("training_ready_units.accepted.jsonl"),
                        prefix.with_name("training_ready_units.quality-report.json"),
                    ]
                )
        if step == "teach":
            outputs = [self.workspace / "teaching_units.jsonl", self._teach_marker_path()]
            if self.spec.teach_llm_enabled:
                outputs.append(self.workspace / "teaching_units_refined.jsonl")
            return outputs
        return mapping.get(step, [])

    def _resolve_training_output_dir(self) -> Path:
        if self.spec.training_output_dir:
            path = Path(self.spec.training_output_dir)
            return path if path.is_absolute() else self.workspace / path
        run_id = str(self.run_id or "run").strip()
        safe_run_id = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in run_id)
        return ROOT / "storage" / "models" / "training_runs" / safe_run_id

    def _resolve_version_dataset(self) -> Optional[Path]:
        candidates = [
            (self.workspace / "quality_filtered.jsonl", "quality_filtered_merged.jsonl"),
            (self.workspace / "training_mistral_instruct.jsonl", "training_mistral_instruct.jsonl"),
            (self.workspace / "training_ready_units.jsonl", "training_ready_units.jsonl"),
            (self._train_chunks_dedup_output_dir(), "train_chunks_dedup_merged.jsonl"),
            (self._train_chunks_dedup_output_file(), "train_chunks_dedup_merged.jsonl"),
            (self._train_chunks_output_dir(), "train_chunks_merged.jsonl"),
            (self._train_chunks_output_file(), "train_chunks_merged.jsonl"),
            (self._extracted_output_dir(), "extracted_text_merged.jsonl"),
            (self._extracted_output_file(), "extracted_text_merged.jsonl"),
        ]
        transcribed = self._resolve_transcribed_dataset()
        if transcribed:
            candidates.append((transcribed, transcribed.name))
        for path, merge_name in candidates:
            if not path.exists():
                continue
            if path.is_dir():
                merged = self._merge_jsonl_dir(path, merge_name)
                if merged:
                    return merged
                continue
            return path
        return None

    def _write_dataset_version(self) -> Optional[Path]:
        dataset_path = self._resolve_version_dataset()
        if not dataset_path or not dataset_path.exists():
            return None

        record_count = None
        if dataset_path.suffix == ".jsonl":
            record_count = self._count_jsonl(dataset_path)

        dataset_bytes = dataset_path.stat().st_size
        dataset_hash = self._hash_file(dataset_path)

        lineage = {
            "sources": self.spec.sources,
            "search_terms": self.spec.search_terms,
            "pipeline_manifest": str(self.manifest_path),
            "scan_index": self.outputs.get("scan_index"),
            "dataset_manifest": self.outputs.get("dataset_manifest"),
            "download_manifest": self.outputs.get("download_manifest"),
            "train_candidates": self.outputs.get("train_candidates"),
            "transcribed_text": self.outputs.get("transcribed_text"),
            "extracted_text": self.outputs.get("extracted_text"),
            "train_chunks": self.outputs.get("train_chunks"),
            "train_chunks_dedup": self.outputs.get("train_chunks_dedup"),
            "training_ready_units": self.outputs.get("training_ready_units"),
            "quality_report": self.outputs.get("quality_report"),
            "quality_filtered": self.outputs.get("quality_filtered"),
            "training_mistral_instruct": self.outputs.get("training_mistral_instruct"),
        }

        diff = None
        previous = self._find_previous_version()
        if previous:
            diff = self._diff_datasets(previous["dataset_path"], dataset_path)
            diff.update(
                {
                    "previous_run_id": previous["payload"].get("run_id"),
                    "previous_version": str(previous["version_path"]),
                    "previous_records": previous["payload"].get("dataset_records"),
                    "current_records": record_count,
                }
            )

        basis = {
            "run_id": self.run_id,
            "dataset_sha256": dataset_hash,
            "dataset_bytes": dataset_bytes,
            "dataset_records": record_count or 0,
            "manifest": str(self.manifest_path),
            "sources": sorted(str(item) for item in self.spec.sources),
            "search_terms": sorted(str(item) for item in self.spec.search_terms),
        }
        lineage_id = compute_lineage_id(basis)

        payload = {
            "run_id": self.run_id,
            "created_at": self.created_at,
            "dataset_path": str(dataset_path),
            "dataset_bytes": dataset_bytes,
            "dataset_records": record_count,
            "dataset_sha256": dataset_hash,
            "lineage_id": lineage_id,
            "lineage": lineage,
            "diff": diff,
        }
        out_path = self.workspace / "dataset_version.json"
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        self.outputs["dataset_version"] = str(out_path)
        self.stats["dataset_version"] = {
            "records": record_count,
            "bytes": dataset_bytes,
            "previous_run_id": diff.get("previous_run_id") if diff else None,
            "lineage_id": lineage_id,
        }
        index_entry = {
            "run_id": payload["run_id"],
            "created_at": payload["created_at"],
            "dataset_path": payload["dataset_path"],
            "dataset_sha256": payload["dataset_sha256"],
            "dataset_bytes": payload["dataset_bytes"],
            "dataset_records": payload["dataset_records"],
            "lineage_id": payload["lineage_id"],
        }
        _append_dataset_version_index(index_entry)
        return out_path

    def _find_previous_version(self) -> Optional[Dict[str, Any]]:
        root = self.spec.workspace_root.expanduser().resolve()
        if not root.exists():
            return None
        candidates = []
        for entry in root.iterdir():
            if not entry.is_dir() or entry == self.workspace:
                continue
            version_path = entry / "dataset_version.json"
            if not version_path.exists():
                continue
            try:
                payload = json.loads(version_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            dataset_path = payload.get("dataset_path")
            if not dataset_path:
                continue
            dataset_path = Path(dataset_path)
            if not dataset_path.is_absolute():
                dataset_path = entry / dataset_path
            if not dataset_path.exists():
                continue
            created_at = payload.get("created_at")
            if not created_at:
                created_at = time.strftime(
                    "%Y-%m-%dT%H:%M:%SZ", time.gmtime(version_path.stat().st_mtime)
                )
            candidates.append((created_at, payload, dataset_path, version_path))

        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        created_at, payload, dataset_path, version_path = candidates[-1]
        return {
            "created_at": created_at,
            "payload": payload,
            "dataset_path": dataset_path,
            "version_path": version_path,
        }

    def _diff_datasets(self, previous: Path, current: Path) -> Dict[str, Any]:
        prev_hashes, prev_limited = self._hash_jsonl_lines(previous, DATASET_DIFF_MAX_RECORDS)
        curr_hashes, curr_limited = self._hash_jsonl_lines(current, DATASET_DIFF_MAX_RECORDS)
        added = len(curr_hashes - prev_hashes)
        removed = len(prev_hashes - curr_hashes)
        unchanged = len(curr_hashes & prev_hashes)
        return {
            "added": added,
            "removed": removed,
            "unchanged": unchanged,
            "diff_basis": "line_hash",
            "sample_limit": DATASET_DIFF_MAX_RECORDS,
            "sampled_previous": len(prev_hashes),
            "sampled_current": len(curr_hashes),
            "limited": prev_limited or curr_limited,
        }

    @staticmethod
    def _hash_jsonl_lines(path: Path, max_records: int) -> Tuple[set[str], bool]:
        hashes: set[str] = set()
        limited = False
        count = 0
        with path.open("r", encoding="utf-8") as handle:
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

    def _register_trained_model(self, dataset_version_path: Optional[Path]) -> Optional[Path]:
        trained_dir = self.outputs.get("trained_model")
        if not trained_dir:
            return None
        output_dir = Path(trained_dir)
        if not output_dir.exists():
            return None

        registry_dir = Path("storage") / "models"
        registry_dir.mkdir(parents=True, exist_ok=True)
        registry_path = registry_dir / "registry.json"

        dataset_path = self._resolve_training_dataset()
        quality_report = self.outputs.get("quality_report")
        quality_summary = self._summarize_quality_report(quality_report)
        eval_report = self.outputs.get("eval_report")
        eval_summary = self._summarize_eval_report(eval_report)

        eval_reports = []
        if quality_report:
            eval_reports.append(
                {"type": "quality_gate", "path": quality_report, "summary": quality_summary}
            )
        if eval_report:
            eval_reports.append({"type": "dataset_eval", "path": eval_report, "summary": eval_summary})

        version_payload = (
            self._read_json_file(dataset_version_path)
            if dataset_version_path and dataset_version_path.exists()
            else None
        )
        entry = {
            "run_id": self.run_id,
            "task": self.spec.task,
            "model_id": self.spec.training_model_id,
            "output_dir": str(output_dir),
            "dataset_path": str(dataset_path) if dataset_path else None,
            "dataset_version": str(dataset_version_path) if dataset_version_path else None,
            "lineage_id": version_payload.get("lineage_id") if isinstance(version_payload, dict) else None,
            "eval_reports": eval_reports,
            "pipeline_manifest": str(self.manifest_path),
        }

        if not entry["model_id"]:
            entry["model_id"] = self._infer_model_id_from_output(output_dir)

        registry = self._load_model_registry(registry_path)
        updated = False
        for idx, existing in enumerate(registry):
            if existing.get("run_id") == self.run_id:
                entry = self._merge_registry_entry(existing, entry)
                registry[idx] = entry
                updated = True
                break
        if not updated:
            registry.append(entry)
        registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")

        self.outputs["model_registry"] = str(registry_path)
        self.stats["model_registry"] = {"entries": len(registry)}
        return registry_path

    def _register_training_run(self, dataset_version_path: Optional[Path]) -> Optional[Path]:
        trained_dir = self.outputs.get("trained_model")
        if not trained_dir:
            return None
        output_dir = Path(trained_dir)
        if not output_dir.exists():
            return None

        registry_dir = Path("storage") / "training"
        registry_dir.mkdir(parents=True, exist_ok=True)
        registry_path = registry_dir / "registry.json"

        dataset_path = self._resolve_training_dataset()
        report_path = self.outputs.get("training_report")
        export_path = self.outputs.get("training_export")
        report_payload = None
        if report_path:
            report_payload = self._read_json_file(Path(report_path))

        model_id = self.spec.training_model_id or self._infer_model_id_from_output(output_dir)
        version_payload = (
            self._read_json_file(dataset_version_path)
            if dataset_version_path and dataset_version_path.exists()
            else None
        )
        entry = {
            "run_id": self.run_id,
            "task": self.spec.task,
            "created_at": self.created_at,
            "engine": report_payload.get("engine")
            if isinstance(report_payload, dict)
            else self.stats.get("training_engine"),
            "status": report_payload.get("status")
            if isinstance(report_payload, dict)
            else self.stats.get("training_status"),
            "model_id": model_id,
            "output_dir": str(output_dir),
            "dataset_path": str(dataset_path) if dataset_path else None,
            "dataset_version": str(dataset_version_path) if dataset_version_path else None,
            "lineage_id": version_payload.get("lineage_id") if isinstance(version_payload, dict) else None,
            "training_report": report_path,
            "training_export": export_path,
            "training_args": report_payload.get("args") if isinstance(report_payload, dict) else None,
            "training_script": report_payload.get("script_path") if isinstance(report_payload, dict) else None,
            "pipeline_manifest": str(self.manifest_path),
        }

        registry = self._load_training_registry(registry_path)
        updated = False
        for idx, existing in enumerate(registry):
            if existing.get("run_id") == self.run_id:
                registry[idx] = self._merge_training_registry_entry(existing, entry)
                updated = True
                break
        if not updated:
            registry.append(entry)
        registry_path.write_text(json.dumps(registry, ensure_ascii=True, indent=2), encoding="utf-8")

        self.outputs["training_registry"] = str(registry_path)
        self.stats["training_registry"] = {"entries": len(registry)}
        index_payload = {
            "run_id": self.run_id,
            "dataset_version": str(dataset_version_path) if dataset_version_path else None,
            "lineage_id": entry.get("lineage_id"),
            "model_id": entry.get("model_id"),
            "training_report": entry.get("training_report"),
            "training_export": entry.get("training_export"),
            "engine": entry.get("engine"),
            "status": entry.get("status"),
        }
        _append_run_model_index(index_payload)
        return registry_path

    @staticmethod
    def _load_model_registry(path: Path) -> List[Dict[str, Any]]:
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
        if isinstance(payload, list):
            return payload
        return []

    @staticmethod
    def _load_training_registry(path: Path) -> List[Dict[str, Any]]:
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
        if isinstance(payload, list):
            return payload
        return []

    @staticmethod
    def _merge_registry_entry(existing: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
        merged = dict(existing)
        for key, value in incoming.items():
            if value not in (None, "", [], {}):
                merged[key] = value
        merged["eval_reports"] = DataCurationPipeline._merge_eval_reports(
            existing.get("eval_reports"), incoming.get("eval_reports")
        )
        return merged

    @staticmethod
    def _merge_training_registry_entry(
        existing: Dict[str, Any], incoming: Dict[str, Any]
    ) -> Dict[str, Any]:
        merged = dict(existing)
        for key, value in incoming.items():
            if value not in (None, "", [], {}):
                merged[key] = value
        return merged

    @staticmethod
    def _merge_eval_reports(
        existing: Optional[List[Dict[str, Any]]],
        incoming: Optional[List[Dict[str, Any]]],
    ) -> List[Dict[str, Any]]:
        def score(report: Dict[str, Any]) -> int:
            summary = report.get("summary") or {}
            return sum(
                1 for value in summary.values() if value not in (None, 0, 0.0, "", [], {})
            )

        merged: Dict[str, Dict[str, Any]] = {}
        order: List[str] = []

        def add_report(report: Dict[str, Any]) -> None:
            r_type = report.get("type")
            if not r_type:
                return
            if r_type not in merged:
                merged[r_type] = report
                order.append(r_type)
                return
            if score(report) >= score(merged[r_type]):
                merged[r_type] = report

        for report in existing or []:
            add_report(report)
        for report in incoming or []:
            add_report(report)

        return [merged[r_type] for r_type in order]

    @staticmethod
    def _infer_model_id_from_output(output_dir: Path) -> Optional[str]:
        train_stub = output_dir / "train_stub.json"
        payload = DataCurationPipeline._read_json_file(train_stub)
        if isinstance(payload, dict):
            model_id = payload.get("model_id")
            if model_id:
                return model_id

        adapter_config = output_dir / "adapter_config.json"
        payload = DataCurationPipeline._read_json_file(adapter_config)
        if isinstance(payload, dict):
            for key in ("base_model_name_or_path", "model_name_or_path", "base_model"):
                model_id = payload.get(key)
                if model_id:
                    return model_id

        return None

    @staticmethod
    def _read_json_file(path: Path) -> Optional[Dict[str, Any]]:
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    @staticmethod
    def _summarize_quality_report(path: Optional[str]) -> Optional[Dict[str, Any]]:
        if not path:
            return None
        report_path = Path(path)
        if not report_path.exists():
            return None
        try:
            payload = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:
            return None
        keys = [
            "total",
            "kept",
            "dropped_short",
            "dropped_long",
            "dropped_duplicate",
            "dropped_language",
            "dropped_keyword",
        ]
        return {key: payload.get(key) for key in keys}

    @staticmethod
    def _summarize_pipeline_quality(path: Optional[str]) -> Dict[str, object]:
        if not path:
            return {}
        payload = DataCurationPipeline._read_json_file(Path(path))
        if not isinstance(payload, dict):
            return {}
        coverage = payload.get("coverage") or {}
        scan = payload.get("scan") or {}
        summary = {}
        if isinstance(coverage, dict):
            summary["coverage"] = {
                key: {
                    "total": value.get("total_sources"),
                    "covered": value.get("covered_sources"),
                    "coverage_percent": value.get("coverage_percent"),
                }
                for key, value in coverage.items()
                if isinstance(value, dict)
            }
        if isinstance(scan, dict):
            summary["scan"] = {
                "raw_sources": scan.get("raw_sources"),
                "filtered_sources": scan.get("filtered_sources"),
                "dropped_sources": len(scan.get("dropped_sources") or []),
            }
        return summary

    @staticmethod
    def _summarize_eval_report(path: Optional[str]) -> Dict[str, object]:
        if not path:
            return {}
        payload = DataCurationPipeline._read_json_file(Path(path))
        if not isinstance(payload, dict):
            return {}
        keys = [
            "records",
            "text_records",
            "avg_chars",
            "avg_tokens",
            "min_chars",
            "max_chars",
            "language_counts",
        ]
        return {key: payload.get(key) for key in keys}

    def _dataset_lineage_payload(self) -> Dict[str, object]:
        path_str = self.outputs.get("dataset_version")
        if not path_str:
            return {}
        path = Path(path_str)
        payload = self._read_json_file(path)
        return {
            "path": str(path),
            "lineage_id": (payload or {}).get("lineage_id"),
            "dataset_sha256": (payload or {}).get("dataset_sha256"),
            "dataset_records": (payload or {}).get("dataset_records"),
        }

    @staticmethod
    def _summarize_eval_report(path: Optional[str]) -> Optional[Dict[str, Any]]:
        if not path:
            return None
        report_path = Path(path)
        if not report_path.exists():
            return None
        try:
            payload = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:
            return None
        keys = [
            "records",
            "text_records",
            "avg_chars",
            "avg_tokens",
            "min_chars",
            "max_chars",
        ]
        summary = {key: payload.get(key) for key in keys}
        language_counts = payload.get("language_counts")
        if isinstance(language_counts, dict):
            top_langs = sorted(
                language_counts.items(), key=lambda x: x[1], reverse=True
            )[:3]
            summary["top_languages"] = top_langs
        return summary

    @staticmethod
    def _path_exists(path: Path) -> bool:
        if path.is_dir():
            return path.exists() and any(path.iterdir())
        return path.exists()

    def _merge_transcriptions(self) -> bool:
        extracted_target = Path(
            self.outputs.get("extracted_text", str(self._extracted_output_file()))
        )
        transcribed_inputs = self._resolve_transcribed_inputs()
        if not transcribed_inputs:
            return False
        merged = True
        normalized_transcriptions = self._normalized_transcription_lines(transcribed_inputs)
        if not normalized_transcriptions:
            if extracted_target.is_dir():
                extracted_target.mkdir(parents=True, exist_ok=True)
            elif not extracted_target.exists():
                extracted_target.parent.mkdir(parents=True, exist_ok=True)
                extracted_target.write_text("", encoding="utf-8")
            return True

        if extracted_target.is_dir():
            extracted_target.mkdir(parents=True, exist_ok=True)
            # Per-file extraction output is uncommon for small runs, but it
            # must obey the same replacement rule as the single JSONL path.
            # Keep one canonical merged file and let the next teach step use
            # that file instead of mixing the original parts with transcripts.
            merged_path = self.workspace / "extracted_text_merged.jsonl"
            existing_lines: list[str] = []
            for part in sorted(extracted_target.glob("*.jsonl")):
                existing_lines.extend(
                    line.strip()
                    for line in part.read_text(encoding="utf-8", errors="replace").splitlines()
                    if line.strip()
                )
            self._write_transcription_merged_file(
                merged_path,
                existing_lines,
                normalized_transcriptions,
            )
            self.outputs["extracted_text"] = str(merged_path)
            self._update_extract_stats(merged_path)
            return merged

        existing_lines = []
        if extracted_target.exists():
            existing_lines = [
                line.strip()
                for line in extracted_target.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
                if line.strip()
            ]
        self._write_transcription_merged_file(
            extracted_target,
            existing_lines,
            normalized_transcriptions,
        )
        self._update_extract_stats(extracted_target)
        return merged

    @staticmethod
    def _record_source_key(record: object) -> Optional[str]:
        if not isinstance(record, dict):
            return None
        source_hash = str(record.get("source_sha256") or "").strip()
        if source_hash:
            return f"sha256:{source_hash}"
        for field in ("source_path", "path"):
            value = str(record.get(field) or "").strip()
            if value:
                return f"path:{os.path.normpath(value)}"
        source_file = str(record.get("source_file") or "").strip()
        return f"file:{source_file}" if source_file else None

    def _normalized_transcription_lines(self, paths: Iterable[Path]) -> list[str]:
        lines: list[str] = []
        seen: set[str] = set()
        for transcribed_path in paths:
            with transcribed_path.open("r", encoding="utf-8") as inp:
                for line in self._iter_transcription_lines(inp):
                    if not line.strip():
                        continue
                    fingerprint = hashlib.sha256(line.encode("utf-8")).hexdigest()
                    if fingerprint in seen:
                        continue
                    seen.add(fingerprint)
                    lines.append(line)
        return lines

    def _write_transcription_merged_file(
        self,
        output_path: Path,
        existing_lines: Iterable[str],
        transcription_lines: Iterable[str],
    ) -> None:
        transcription_lines = list(transcription_lines)
        replacement_keys: set[str] = set()
        for raw in transcription_lines:
            try:
                record = json.loads(raw)
            except json.JSONDecodeError:
                continue
            key = self._record_source_key(record)
            if key:
                replacement_keys.add(key)

        retained: list[str] = []
        for raw in existing_lines:
            line = raw.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                # Preserve malformed extraction output for diagnostics; it is
                # still rejected by the downstream builder/validator.
                retained.append(line)
                continue
            key = self._record_source_key(record)
            if key and key in replacement_keys:
                continue
            retained.append(line)

        payload = "".join(f"{line}\n" for line in [*retained, *transcription_lines])
        temporary = output_path.with_name(f".{output_path.name}.{uuid.uuid4().hex}.tmp")
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(output_path)

    def _iter_transcription_lines(self, handle: Iterable[str]) -> Iterable[str]:
        """Yield all transcript records while completing their provenance.

        ``transcribe_media.py`` intentionally emits a compact media record.
        The transcript becomes part of the extraction stream at this point,
        so this is the boundary where the original media hash and extraction
        method must be attached before teaching-unit generation/export.
        Invalid non-empty lines are retained verbatim for debuggability.
        """
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                yield line
                continue
            if not isinstance(record, dict):
                yield line
                continue

            source_path = str(record.get("source_path") or record.get("path") or "").strip()
            if source_path:
                record["source_path"] = source_path
                if not record.get("source_file"):
                    record["source_file"] = Path(source_path).name
                if not record.get("source_sha256"):
                    source = Path(source_path).expanduser()
                    if not source.is_absolute() and not source.is_file():
                        workspace_source = (self.workspace / source).resolve()
                        if workspace_source.is_file():
                            source = workspace_source
                    if source.is_file():
                        try:
                            record["source_sha256"] = DataCurationPipeline._hash_file(source)
                        except OSError:
                            pass
            extraction_method = str(record.get("extraction_method") or "").strip()
            if not extraction_method:
                if str(record.get("engine") or "").strip().lower() == "subtitle":
                    extraction_method = "subtitle_transcription"
                else:
                    extraction_method = "speech_transcription"
                record["extraction_method"] = extraction_method
            yield json.dumps(record, ensure_ascii=False)

    def _update_extract_marker_merge(
        self,
        *,
        extract_marker: Dict[str, Any],
        transcribe_marker: Optional[Dict[str, Any]],
        merged_at: Optional[str] = None,
    ) -> None:
        payload = dict(extract_marker)
        payload["transcribe_merged"] = True
        payload["transcribe_merge_completed_at"] = merged_at or _now_iso()
        if transcribe_marker:
            payload["transcribe_marker_completed_at"] = transcribe_marker.get("completed_at")
            try:
                payload["transcribe_records"] = int(transcribe_marker.get("records") or 0)
            except (TypeError, ValueError):
                payload["transcribe_records"] = 0
        path = self._extract_marker_path()
        path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        self.outputs["extract_marker"] = str(path)

    def _merge_transcriptions_if_needed(self) -> bool:
        extract_marker = self._read_extract_marker()
        if not extract_marker:
            return False
        transcribe_marker = self._read_transcribe_marker()
        if not transcribe_marker:
            return False
        output_path = extract_marker.get("output")
        if output_path:
            output_path = Path(str(output_path))
            if not self._path_exists(output_path):
                return False
        transcribed_inputs = self._resolve_transcribed_inputs()
        if not transcribed_inputs:
            return False

        merged_flag = extract_marker.get("transcribe_merged")
        extract_completed = extract_marker.get("completed_at")
        transcribe_completed = transcribe_marker.get("completed_at")
        marker_completed = extract_marker.get("transcribe_marker_completed_at")

        if merged_flag is True:
            if marker_completed and transcribe_completed and marker_completed == transcribe_completed:
                return False
            warning = (
                "transcribe_marker_changed_after_merge"
                if transcribe_completed
                else "transcribe_marker_missing_after_merge"
            )
            self.stats.setdefault("transcribe_merge_warnings", []).append(warning)
            return False

        if merged_flag is None:
            if extract_completed and transcribe_completed and extract_completed >= transcribe_completed:
                return False

        merged = self._merge_transcriptions()
        if merged:
            merged_at = _now_iso()
            self._update_extract_marker_merge(
                extract_marker=extract_marker,
                transcribe_marker=transcribe_marker,
                merged_at=merged_at,
            )
            self.stats.setdefault("transcribe_merge", {}).update(
                {"merged": True, "merged_at": merged_at}
            )
        return merged

    @staticmethod
    def _count_jsonl(path: Path) -> int:
        if path.is_dir():
            total = 0
            for candidate in sorted(path.glob("*.jsonl")):
                total += DataCurationPipeline._count_jsonl(candidate)
            return total
        count = 0
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    count += 1
        return count
