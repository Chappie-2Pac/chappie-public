from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_SETTINGS_PATH = Path("storage") / "settings.json"
_SETTINGS_ENV = os.environ.get("CHAPPIE_SETTINGS_PATH", "").strip()
SETTINGS_PATH = Path(_SETTINGS_ENV) if _SETTINGS_ENV else DEFAULT_SETTINGS_PATH

WORKFLOW_DEFAULTS: Dict[str, Any] = {
    "auto_boost": False,
    "use_tools": False,
    "thinking_mode": "adaptive",
    "max_thinking_tokens": None,
    "temperature": None,
}

PIPELINE_DEFAULTS: Dict[str, Any] = {
    "mode": "lite",
    "pipeline_source": "",
    "auto_batch": True,
    "auto_batch_threshold_gb": 5.0,
    "auto_batch_target_gb": 0.0,
    "auto_batch_inbox_root": "storage/inbox/auto_batches",
    "auto_batch_mode": "copy",
    "auto_batch_max_batches": 0,
    "search_score_mode": "rank",
    "search_score_min": 0.0,
    "search_score_top_k": 0,
    "download_backend": "auto",
    "download_wait": True,
    "download_seed": False,
    "download_seed_ratio": 0.02,
    "download_seed_time_min": 15,
    "download_upload_kbps": 200,
    "download_max_bytes": 50 * 1024 * 1024,
    "download_cache_mode": "off",
    "download_cache_dir": "",
    "transmission_host": "127.0.0.1",
    "transmission_port": 9091,
    "transmission_user": "",
    "transmission_pass": "",
    "transcribe": False,
    "transcribe_engine": "auto",
    "transcribe_device": "cuda",
    "transcribe_auto_language": False,
    "transcribe_language": "",
    "transcribe_quality_preset": "balanced",
    "transcribe_prefer_subtitles": False,
    "transcribe_subtitle_policy": "",
    "transcribe_subtitle_quality_check": False,
    "transcribe_subtitle_min_chars": 200,
    "transcribe_subtitle_min_words": 0,
    "transcribe_subtitle_min_alnum_ratio": 0.0,
    "transcribe_subtitle_max_repeat_line_ratio": 0.0,
    "transcribe_subtitle_audit": False,
    "transcribe_subtitle_audit_threshold": 0.85,
    "transcribe_subtitle_audit_output": "",
    "transcribe_subtitle_missing_path": "",
    "transcribe_subtitle_audit_fallback": False,
    "transcribe_faster_whisper_batch_size": 0,
    "transcribe_faster_whisper_beam_size": 0,
    "transcribe_faster_whisper_compute_type": "float32",
    "transcribe_faster_whisper_cpu_threads": 0,
    "transcribe_faster_whisper_vad_filter": False,
    "transcribe_auto_tune": False,
    "transcribe_language_order": [],
    "transcribe_ocr_pdf": False,
    "transcribe_ocr_engine": "tesseract",
    "transcribe_ocr_lang": "deu+eng",
    "transcribe_ocr_policy": "",
    "transcribe_pdf_images": False,
    "transcribe_pdf_images_dir": "",
    "fast_transcribe_preextract": False,
    "fast_transcribe_preextract_workers": 2,
    "fast_transcribe_preextract_hwaccel": "auto",
    "fast_transcribe_preextract_keep": False,
    "fast_transcribe_preextract_allow_fallback": False,
    "fast_transcribe_preextract_dir": "",
    "allowlist_file": "",
    "denylist_file": "",
    "scan_language_map": "",
    "scan_languages": [],
    "scan_language_include_unknown": False,
    "chunk_engine": "rust",
    "chunk_engine_bin": "",
    "chunk_tokenizer_json": "storage/tokenizers/mistral-7b-instruct-v0.3/tokenizer.json",
    "code_max_lines": 220,
    "code_overlap_lines": 40,
    "dedup_engine": "rust",
    "dedup_engine_bin": "",
    "parquet_mirror": False,
    "parquet_mirror_dir": "",
    "performance_preset": "auto",
    "performance_large_run_threshold": 200,
    "progressive_enabled": True,
    "auto_denylist": True,
    "auto_verify": False,
    "quality": False,
    "quality_min_chars": 200,
    "quality_max_chars": 4000,
    "quality_lang": "",
    "quality_keywords_from_dataset": True,
    "quality_keyword_field": "keywords",
    "quality_keyword_min_hits": 1,
    "evaluate": False,
    "eval_max_records": None,
    "train_stub": False,
    "train_engine": "auto",
    "train_allow_download": False,
    "train_model_id": "storage/models/Qwen__Qwen2.5-3B-Instruct",
    "train_args": [],
    "teach_llm": False,
    "teach_llm_thinking_mode": "fast",
    "teach_llm_boost_mode": "auto",
    "teach_llm_max_tokens": None,
    "teach_llm_max_output_chars": 4000,
    "teach_llm_require_quote": True,
    "teach_llm_quote_min_words": 4,
    "teach_llm_max_retries": 2,
    "teach_quality": False,
    "teach_quality_preset": "",
    "rkc": False,
    "curriculum": False,
}

PIPELINE_PRESETS: Dict[str, Dict[str, Any]] = {
    "standard-full": {
        "mode": "full",
        "auto_verify": True,
        "auto_batch": True,
        "auto_batch_threshold_gb": 5.0,
        "auto_batch_target_gb": 0.0,
        "transcribe": True,
        "transcribe_auto_language": True,
        "transcribe_auto_tune": True,
        "transcribe_ocr_pdf": True,
        "transcribe_ocr_engine": "tesseract",
        "transcribe_ocr_lang": "deu+eng",
        "transcribe_pdf_images": True,
        "fast_transcribe_preextract": True,
        "fast_transcribe_preextract_allow_fallback": True,
        "fast_transcribe_preextract_hwaccel": "cuda",
        "fast_transcribe_preextract_workers": 2,
        "quality": True,
        "evaluate": True,
        "teach_quality": True,
        "rkc": True,
        "curriculum": True,
        "auto_denylist": True,
    },
    "accuracy-high": {
        "mode": "full",
        "auto_verify": True,
        "auto_batch": True,
        "auto_batch_threshold_gb": 5.0,
        "auto_batch_target_gb": 0.0,
        "transcribe": True,
        "transcribe_auto_language": True,
        "transcribe_quality_preset": "high-accuracy",
        "transcribe_subtitle_policy": "prefer",
        "transcribe_subtitle_audit": True,
        "transcribe_subtitle_audit_fallback": True,
        "transcribe_ocr_pdf": True,
        "transcribe_ocr_engine": "tesseract",
        "transcribe_ocr_lang": "deu+eng",
        "transcribe_pdf_images": True,
        "quality": True,
        "evaluate": True,
        "teach_quality": True,
        "teach_quality_preset": "strict",
        "rkc": True,
        "curriculum": True,
        "auto_denylist": True,
    },
    "accuracy-max": {
        "mode": "full",
        "auto_verify": True,
        "auto_batch": True,
        "auto_batch_threshold_gb": 5.0,
        "auto_batch_target_gb": 0.0,
        "transcribe": True,
        "transcribe_auto_language": True,
        "transcribe_quality_preset": "max-accuracy",
        "transcribe_subtitle_policy": "prefer",
        "transcribe_subtitle_audit": True,
        "transcribe_subtitle_audit_threshold": 0.9,
        "transcribe_subtitle_audit_fallback": True,
        "transcribe_ocr_pdf": True,
        "transcribe_ocr_engine": "tesseract",
        "transcribe_ocr_lang": "deu+eng",
        "transcribe_pdf_images": True,
        "quality": True,
        "evaluate": True,
        "teach_quality": True,
        "teach_quality_preset": "strict",
        "rkc": True,
        "curriculum": True,
        "auto_denylist": True,
    },
    "train-curriculum": {
        "train_args": [
            "--determinism=soft",
            "--seed=42",
            "--curriculum-mode=topic-difficulty",
            "--curriculum-difficulty-order=easy-first",
            "--no-shuffle",
        ],
    },
    "train-unsloth": {
        "train_engine": "unsloth",
        "train_allow_download": True,
    },
}

SEARCH_MODULE_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "searxng": {
        "enabled": True,
        "url": "",
        "timeout": 15,
        "max_results": 200,
    },
    "duckduckgo": {
        "enabled": True,
        "max_results": 25,
    },
    "qbittorrent": {
        "enabled": True,
        "url": "",
        "username": "",
        "password": "",
        "plugins": "all",
        "category": "all",
        "download_dir": "",
    },
    "qbittorrent_cli": {
        "enabled": True,
        "command": "",
        "timeout": 30,
    },
    "archie": {
        "enabled": True,
        "url": "",
        "timeout": 20,
        "max_results": 200,
    },
    "ftp_auto": {
        "enabled": True,
        "port": 21,
        "base_dir": "/",
        "max_depth": 3,
        "timeout": 20,
        "max_results": 200,
        "seed_hosts": [
            "ftp.agh.edu.pl",
            "ftp.icm.edu.pl",
            "ftp.jaist.ac.jp",
            "ftp.kaist.ac.kr",
            "ftp.linux.edu.lv",
            "ftp.tku.edu.tw",
            "ftp.uni-hannover.de",
            "ftp.uni-kl.de",
            "ftp.uni-mainz.de",
            "ftp.uni-sofia.bg",
            "ftp.uni-stuttgart.de",
            "ftp.univ-pau.fr",
            "ftp.yz.yamagata-u.ac.jp",
            "ftp.debian.org",
            "ftp.fau.de",
            "ftp.gnu.org",
        ],
    },
    "ftp": {
        "enabled": True,
        "host": "",
        "port": 21,
        "user": "",
        "password": "",
        "base_dir": "/",
        "max_depth": 3,
        "timeout": 20,
        "max_results": 200,
        "seed_hosts": [
            "ftp.agh.edu.pl",
            "ftp.icm.edu.pl",
            "ftp.jaist.ac.jp",
            "ftp.kaist.ac.kr",
            "ftp.linux.edu.lv",
            "ftp.tku.edu.tw",
            "ftp.uni-hannover.de",
            "ftp.uni-kl.de",
            "ftp.uni-mainz.de",
            "ftp.uni-sofia.bg",
            "ftp.uni-stuttgart.de",
            "ftp.univ-pau.fr",
            "ftp.yz.yamagata-u.ac.jp",
            "ftp.debian.org",
            "ftp.fau.de",
            "ftp.gnu.org",
        ],
    },
    "gopher": {
        "enabled": True,
        "host": "",
        "port": 70,
        "selector": "",
        "timeout": 20,
        "max_results": 200,
        "seed_hosts": [
            "gopher.floodgap.com",
            "gopher.quux.org",
            "gopher.club",
            "sdf.org",
        ],
    },
    "veronica": {
        "enabled": True,
        "host": "",
        "port": 70,
        "selector": "v2/vs",
        "timeout": 20,
        "max_results": 200,
        "seed_hosts": [
            "gopher.floodgap.com",
            "gopher.quux.org",
            "gopher.club",
            "sdf.org",
        ],
    },
}


def _clone_search_module_defaults() -> Dict[str, Dict[str, Any]]:
    return copy.deepcopy(SEARCH_MODULE_DEFAULTS)

DEFAULT_SETTINGS: Dict[str, Any] = {
    "language": "de",
    "model_languages": ["de", "en"],
    "ui_preset": "balanced",
    "ui_sidebar_mode": "inline",
    "ui_sidebar_state_path": "storage/ui/sidebar_state.json",
    "ui_sidebar_refresh_seconds": 2.0,
    "advanced_mode": False,
    "offer_mistral_on_help": True,
    "llm_front_enabled": False,
    "auto_start_llm_front": False,
    "auto_start_mistral": False,
    "llm_front_orchestrate": True,
    "llm_front_store_memory": True,
    "llm_front_history_limit": 12,
    "llm_front_tool_max_calls": 2,
    "llm_front_prompt": "llm>",
    "llm_doctor_on_start": True,
    "llm_interface_mode": "deterministic",
    "llm_interface_use_kb": False,
    "llm_interface_kb_profile": "docs",
    "llm_interface_kb_path": "storage/llm/knowledge_base.jsonl",
    "llm_interface_kb_path_docs": "storage/llm/knowledge_base.jsonl",
    "llm_interface_kb_path_code": "storage/llm/knowledge_base_code.jsonl",
    "llm_interface_kb_top_k": 3,
    "llm_interface_kb_min_score": 0.05,
    "llm_interface_kb_max_entries": 5000,
    "auto_boost": True,
    "auto_boost_llm_answer": False,
    "auto_boost_show_prompt": True,
    "auto_boost_show_warnings": True,
    "cli_show_json": True,
    "cli_show_summary": True,
    "cli_prompt": "chappie>",
    "pipeline_preset_default": "",
    "pipeline_presets": {},
    "boost_llm_strategy": "auto",
    "boost_llm_provider": "transformers",
    "boost_llm_model_id": "",
    "boost_llm_quantization": "4bit",
    "boost_llm_max_gpu_memory_gb": 3.0,
    "boost_max_gpu_memory_gb": None,
    "boost_answer_thinking_mode": "fast",
    "boost_answer_max_tokens": 128,
    "boost_answer_max_chars": 1200,
    "booster_enable_memory": True,
    "booster_enable_project_files": True,
    "booster_enable_artifacts": True,
    "booster_enable_system": True,
    "booster_enable_commands": True,
    "booster_enable_git": True,
    "booster_enable_python_packages": False,
    "booster_command_timeout_seconds": 4,
    "booster_command_max_output_chars": 1000,
    "booster_enable_rkc_artifacts": True,
    "booster_rkc_artifact_limit": 3,
    "booster_rkc_result_limit": 5,
    "booster_enable_web": True,
    "access_guard_enabled": True,
    "access_guard_mode": "persistent",
    "access_guard_hash": "",
    "access_guard_salt": "",
    "access_guard_passphrase_mode": "derived",
    "access_guard_passphrase_algo": "sha256",
    "access_guard_passphrase_key": "",
    "access_guard_allow_rekey": False,
    "access_guard_fingerprint_sha256": "",
    "access_guard_fingerprint_md5": "",
    "access_guard_fingerprint_prev": "",
    "device_id": "",
    "access_guard_ca": {
        "enabled": True,
        "epoch": 1,
        "trust_default": 1.0,
        "trust_min_issue": 0.4,
        "trust_reward": 0.01,
        "trust_penalty": -0.1,
        "max_ttl_seconds": 86400,
        "role_ttl_seconds": {
            "device": 7776000,
            "service": 86400,
            "session": 7200,
            "task": 1800
        },
        "default_scopes": [
            "network.*",
            "pipeline.*",
            "hub.*"
        ],
        "allowed_roles": [
            "device",
            "service",
            "session",
            "task"
        ],
        "revocation_on_violation": True
    },
    "integrity_enabled": True,
    "integrity_autobaseline": True,
    "integrity_fail_on_mismatch": False,
    "integrity_hash_algo": "sha256",
    "integrity_restore_dir": "storage/capsules_ram/modules",
    "integrity_modules": [
        "scripts/run_chappie.py",
        "chappie_core/access_guard.py",
        "chappie_core/access_guard_ca.py",
        "chappie_core/network_policy.py",
        "chappie_core/log_router.py",
        "chappie_core/module_integrity.py",
        "scripts/chappie_fetch.py",
        "workflows/data_curation_pipeline.py"
    ],
    "error_policy": {
        "action": "record_only",
        "max_retries": 0,
        "retry_steps": [
            "search",
            "download"
        ],
        "retry_backoff_seconds": 2.0,
        "retry_backoff_multiplier": 1.5,
        "gpu_overload_limit": 3
    },
    "network_policy": {
        "allow_http": False,
        "allow_https": True,
        "allow_ftp": False,
        "allow_gopher": False,
        "allow_localhost": True,
        "allow_private": False,
        "allow_hosts": [],
        "deny_hosts": [],
        "allow_ports": [],
        "deny_ports": [],
        "max_url_length": 2048,
        "log_blocked": True,
        "log_allowed": False,
    },
    "network_policy_profile": "custom",
    "log_paths": {
        "human_summary": "",
        "security_events": "",
    },
    "search_provider": "none",
    "search_modules": _clone_search_module_defaults(),
    "searx_url": "",
    "qb_cli_command": "",
    "qb_cli_timeout": 30,
    "archie_url": "",
    "archie_timeout": 20,
    "archie_max_results": 200,
    "ftp_host": "",
    "ftp_port": 21,
    "ftp_user": "",
    "ftp_password": "",
    "ftp_base_dir": "/",
    "ftp_max_depth": 3,
    "ftp_timeout": 20,
    "ftp_max_results": 200,
    "ftp_seed_hosts": [],
    "gopher_host": "",
    "gopher_port": 70,
    "gopher_selector": "",
    "gopher_timeout": 20,
    "gopher_max_results": 200,
    "gopher_seed_hosts": [],
    "veronica_host": "",
    "veronica_port": 70,
    "veronica_selector": "",
    "veronica_timeout": 20,
    "veronica_max_results": 200,
    "veronica_seed_hosts": [],
    "search_max_results": 5,
    "wizard_show_help": True,
    "wizard_recommend": True,
    "todo_plan_path": "storage/todo/pipeline_todo.json",
    "todo_mode": "max-performance",
    "todo_max_parallel": 0,
    "todo_max_gpu_parallel": 1,
    "todo_skip_gpu_if_busy": False,
    "todo_gpu_busy_threshold": 70,
    "hub_host": "127.0.0.1",
    "hub_port": 8844,
    "hub_token": "",
    "hub_require_token": True,
    "hub_require_access_guard": True,
    "hub_allow_remote": False,
    "hub_log_requests": False,
    "hub_client_host": "",
    "hub_client_port": 8844,
    "hub_client_token": "",
    "hub_client_cert": "",
    "hub_client_scheme": "http",
    "hub_client_timeout": 10.0,
    "jetson_transport": "ssh",
    "jetson_host": "",
    "jetson_user": "",
    "jetson_port": 22,
    "jetson_target_root": "/home/chappie/chappie",
    "jetson_sync_storage": True,
    "jetson_sync_llm": True,
    "jetson_sync_models": False,
    "jetson_sync_excludes": [],
    "jetson_sync_extra_args": [],
    "pipeline_workspace_root": "",
    "workflow_defaults": WORKFLOW_DEFAULTS.copy(),
    "pipeline_defaults": PIPELINE_DEFAULTS.copy(),
    "reasoning_mode": "auto",
    "reasoning_max_tokens_fast": None,
    "reasoning_max_tokens_deep": None,
}

REASONING_MODULE_DEFAULTS: Dict[str, str] = {
    "llm_front": "fast",
    "llm_tools": "adaptive",
    "workflow": "adaptive",
    "boost": "fast",
}


def resolve_reasoning_mode(settings: Dict[str, Any], module: str) -> str:
    raw = str(settings.get("reasoning_mode", "auto") or "auto").strip().lower()
    if raw in {"auto", "adaptive"}:
        return REASONING_MODULE_DEFAULTS.get(module, "adaptive")
    if raw in {"fast", "deep"}:
        return raw
    return "adaptive"


def resolve_reasoning_max_tokens(settings: Dict[str, Any], mode: str) -> Optional[int]:
    key = f"reasoning_max_tokens_{mode}"
    value = settings.get(key)
    if value is None:
        return None
    try:
        tokens = int(value)
    except (TypeError, ValueError):
        return None
    return max(1, tokens)


def _merge_defaults(defaults: Dict[str, Any], overrides: Any) -> Dict[str, Any]:
    merged = defaults.copy()
    if isinstance(overrides, dict):
        for key, value in overrides.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                nested = merged.get(key, {}).copy()
                nested.update(value)
                merged[key] = nested
            else:
                merged[key] = value
    return merged


def get_workflow_defaults(settings: Dict[str, Any]) -> Dict[str, Any]:
    return _merge_defaults(WORKFLOW_DEFAULTS, settings.get("workflow_defaults"))


def get_pipeline_presets(settings: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    presets = copy.deepcopy(PIPELINE_PRESETS)
    overrides = settings.get("pipeline_presets")
    if isinstance(overrides, dict):
        for name, payload in overrides.items():
            if not isinstance(payload, dict):
                continue
            merged = presets.get(str(name), {}).copy()
            merged.update(payload)
            presets[str(name)] = merged
    return presets


def _parse_preset_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = [item.strip() for item in value.split(",")]
        return [item for item in parts if item]
    if isinstance(value, list):
        items: List[str] = []
        for item in value:
            items.extend(_parse_preset_list(item))
        return items
    return []


def get_pipeline_defaults(
    settings: Dict[str, Any],
    *,
    preset: Optional[Any] = None,
) -> Dict[str, Any]:
    defaults = _merge_defaults(PIPELINE_DEFAULTS, settings.get("pipeline_defaults"))
    preset_names = _parse_preset_list(preset or settings.get("pipeline_preset_default"))
    if not preset_names:
        return defaults
    presets = get_pipeline_presets(settings)
    for name in preset_names:
        payload = presets.get(name)
        if isinstance(payload, dict):
            defaults = _merge_defaults(defaults, payload)
    return defaults


def normalize_search_module_key(provider: str) -> Optional[str]:
    raw = str(provider or "").strip().lower()
    if raw in {"", "none"}:
        return None
    if raw in {"ftp_auto", "ftp-auto", "ftp-discover", "ftp_discover"}:
        return "ftp_auto"
    if raw in {"qbittorrent_cli", "qbittorrent-cli", "qb-cli", "qbt"}:
        return "qbittorrent_cli"
    if raw in {"openweb"}:
        return "duckduckgo"
    return raw


def normalize_search_modules(raw: Any) -> Dict[str, Dict[str, Any]]:
    modules = _clone_search_module_defaults()
    if not isinstance(raw, dict):
        return modules
    for key, value in raw.items():
        if not isinstance(value, dict):
            continue
        normalized = normalize_search_module_key(key)
        if not normalized or normalized not in modules:
            continue
        merged = modules[normalized].copy()
        merged.update(value)
        modules[normalized] = merged
    return modules


def get_search_module(settings: Dict[str, Any], provider: str) -> tuple[Dict[str, Any], bool]:
    modules = settings.get("search_modules")
    if not isinstance(modules, dict):
        modules = {}
    normalized = normalize_search_module_key(provider)
    if not normalized:
        return {}, True
    module = modules.get(normalized)
    if not isinstance(module, dict):
        return {}, True
    enabled = bool(module.get("enabled", True))
    return dict(module), enabled


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, list):
        return not value
    return False


def _apply_search_module_overrides(
    settings: Dict[str, Any], module_keys: set[str]
) -> None:
    modules = settings.get("search_modules")
    if not isinstance(modules, dict):
        return
    if "searxng" in module_keys:
        searx = modules.get("searxng") or {}
        if _is_blank(settings.get("searx_url")) and searx.get("url"):
            settings["searx_url"] = searx.get("url")
    if "archie" in module_keys:
        archie = modules.get("archie") or {}
        if _is_blank(settings.get("archie_url")) and archie.get("url"):
            settings["archie_url"] = archie.get("url")
        if archie.get("timeout") is not None:
            settings["archie_timeout"] = int(archie.get("timeout"))
        if archie.get("max_results") is not None:
            settings["archie_max_results"] = int(archie.get("max_results"))
    if "qbittorrent" in module_keys:
        qb = modules.get("qbittorrent") or {}
        if _is_blank(settings.get("qb_url")) and qb.get("url"):
            settings["qb_url"] = qb.get("url")
        if _is_blank(settings.get("qb_username")) and qb.get("username"):
            settings["qb_username"] = qb.get("username")
        if _is_blank(settings.get("qb_password")) and qb.get("password"):
            settings["qb_password"] = qb.get("password")
        if _is_blank(settings.get("qb_plugins")) and qb.get("plugins"):
            settings["qb_plugins"] = qb.get("plugins")
        if _is_blank(settings.get("qb_category")) and qb.get("category"):
            settings["qb_category"] = qb.get("category")
        if _is_blank(settings.get("qb_download_dir")) and qb.get("download_dir"):
            settings["qb_download_dir"] = qb.get("download_dir")
    if "qbittorrent_cli" in module_keys:
        qb_cli = modules.get("qbittorrent_cli") or {}
        if _is_blank(settings.get("qb_cli_command")) and qb_cli.get("command"):
            settings["qb_cli_command"] = qb_cli.get("command")
        if qb_cli.get("timeout") is not None:
            settings["qb_cli_timeout"] = int(qb_cli.get("timeout"))
    if "ftp" in module_keys:
        ftp = modules.get("ftp") or {}
        if _is_blank(settings.get("ftp_host")) and ftp.get("host"):
            settings["ftp_host"] = ftp.get("host")
        if ftp.get("port") is not None:
            settings["ftp_port"] = int(ftp.get("port"))
        if _is_blank(settings.get("ftp_user")) and ftp.get("user"):
            settings["ftp_user"] = ftp.get("user")
        if _is_blank(settings.get("ftp_password")) and ftp.get("password"):
            settings["ftp_password"] = ftp.get("password")
        if _is_blank(settings.get("ftp_base_dir")) and ftp.get("base_dir"):
            settings["ftp_base_dir"] = ftp.get("base_dir")
        if ftp.get("max_depth") is not None:
            settings["ftp_max_depth"] = int(ftp.get("max_depth"))
        if ftp.get("timeout") is not None:
            settings["ftp_timeout"] = int(ftp.get("timeout"))
        if ftp.get("max_results") is not None:
            settings["ftp_max_results"] = int(ftp.get("max_results"))
        if _is_blank(settings.get("ftp_seed_hosts")) and ftp.get("seed_hosts"):
            settings["ftp_seed_hosts"] = list(ftp.get("seed_hosts"))
    if "ftp_auto" in module_keys:
        ftp_auto = modules.get("ftp_auto") or {}
        if ftp_auto.get("port") is not None:
            settings["ftp_port"] = int(ftp_auto.get("port"))
        if _is_blank(settings.get("ftp_base_dir")) and ftp_auto.get("base_dir"):
            settings["ftp_base_dir"] = ftp_auto.get("base_dir")
        if ftp_auto.get("max_depth") is not None:
            settings["ftp_max_depth"] = int(ftp_auto.get("max_depth"))
        if ftp_auto.get("timeout") is not None:
            settings["ftp_timeout"] = int(ftp_auto.get("timeout"))
        if ftp_auto.get("max_results") is not None:
            settings["ftp_max_results"] = int(ftp_auto.get("max_results"))
        if _is_blank(settings.get("ftp_seed_hosts")) and ftp_auto.get("seed_hosts"):
            settings["ftp_seed_hosts"] = list(ftp_auto.get("seed_hosts"))
    if "gopher" in module_keys:
        gopher = modules.get("gopher") or {}
        if _is_blank(settings.get("gopher_host")) and gopher.get("host"):
            settings["gopher_host"] = gopher.get("host")
        if gopher.get("port") is not None:
            settings["gopher_port"] = int(gopher.get("port"))
        if _is_blank(settings.get("gopher_selector")) and gopher.get("selector"):
            settings["gopher_selector"] = gopher.get("selector")
        if gopher.get("timeout") is not None:
            settings["gopher_timeout"] = int(gopher.get("timeout"))
        if gopher.get("max_results") is not None:
            settings["gopher_max_results"] = int(gopher.get("max_results"))
        if _is_blank(settings.get("gopher_seed_hosts")) and gopher.get("seed_hosts"):
            settings["gopher_seed_hosts"] = list(gopher.get("seed_hosts"))
    if "veronica" in module_keys:
        veronica = modules.get("veronica") or {}
        if _is_blank(settings.get("veronica_host")) and veronica.get("host"):
            settings["veronica_host"] = veronica.get("host")
        if veronica.get("port") is not None:
            settings["veronica_port"] = int(veronica.get("port"))
        if _is_blank(settings.get("veronica_selector")) and veronica.get("selector"):
            settings["veronica_selector"] = veronica.get("selector")
        if veronica.get("timeout") is not None:
            settings["veronica_timeout"] = int(veronica.get("timeout"))
        if veronica.get("max_results") is not None:
            settings["veronica_max_results"] = int(veronica.get("max_results"))
        if _is_blank(settings.get("veronica_seed_hosts")) and veronica.get("seed_hosts"):
            settings["veronica_seed_hosts"] = list(veronica.get("seed_hosts"))


def load_settings(path: Path = SETTINGS_PATH) -> Dict[str, Any]:
    if not path.exists():
        return DEFAULT_SETTINGS.copy()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT_SETTINGS.copy()
    if not isinstance(payload, dict):
        return DEFAULT_SETTINGS.copy()
    merged = DEFAULT_SETTINGS.copy()
    merged.update(payload)
    module_payload_keys: set[str] = set()
    raw_modules = payload.get("search_modules")
    if isinstance(raw_modules, dict):
        for key in raw_modules.keys():
            normalized = normalize_search_module_key(key)
            if normalized:
                module_payload_keys.add(normalized)
    merged["search_modules"] = normalize_search_modules(merged.get("search_modules"))
    if module_payload_keys:
        _apply_search_module_overrides(merged, module_payload_keys)
    merged["workflow_defaults"] = get_workflow_defaults(merged)
    merged["pipeline_defaults"] = get_pipeline_defaults(merged)
    return merged


def save_settings(payload: Dict[str, Any], path: Path = SETTINGS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")


def update_settings(updates: Dict[str, Any], path: Path = SETTINGS_PATH) -> Dict[str, Any]:
    current = load_settings(path)
    current.update(updates)
    save_settings(current, path)
    return current


def normalize_language(value: str) -> str:
    lowered = (value or "").strip().lower()
    if lowered.startswith("de"):
        return "de"
    if lowered.startswith("en"):
        return "en"
    return "en"


def parse_language_list(value: Any) -> List[str]:
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = [item.strip() for item in value.split(",")]
    else:
        items = []
    result = []
    for item in items:
        code = (str(item) or "").strip().lower()
        if not code:
            continue
        result.append(code)
    deduped = []
    for code in result:
        if code not in deduped:
            deduped.append(code)
    return deduped or ["de", "en"]


def format_language_list(languages: List[str]) -> str:
    return ", ".join(languages)
