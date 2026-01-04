from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional


SETTINGS_PATH = Path("storage") / "settings.json"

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
    "transcribe_ocr_pdf": False,
    "transcribe_ocr_engine": "tesseract",
    "transcribe_ocr_lang": "eng",
    "transcribe_pdf_images": False,
    "transcribe_pdf_images_dir": "",
    "performance_preset": "auto",
    "performance_large_run_threshold": 200,
    "progressive_enabled": True,
    "quality": False,
    "quality_min_chars": 200,
    "quality_max_chars": 4000,
    "quality_lang": "",
    "quality_keywords_from_dataset": False,
    "quality_keyword_field": "keywords",
    "quality_keyword_min_hits": 1,
    "evaluate": False,
    "eval_max_records": None,
    "train_stub": False,
    "train_engine": "auto",
    "teach_llm": False,
    "teach_llm_thinking_mode": "fast",
    "teach_llm_boost_mode": "auto",
    "teach_llm_max_tokens": None,
    "rkc": False,
    "curriculum": False,
}

DEFAULT_SETTINGS: Dict[str, Any] = {
    "language": "de",
    "model_languages": ["de", "en"],
    "ui_preset": "balanced",
    "advanced_mode": False,
    "offer_mistral_on_help": True,
    "llm_front_enabled": False,
    "auto_start_llm_front": False,
    "auto_start_mistral": False,
    "llm_front_orchestrate": True,
    "llm_front_store_memory": True,
    "llm_front_history_limit": 12,
    "llm_front_tool_max_calls": 2,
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


def get_pipeline_defaults(settings: Dict[str, Any]) -> Dict[str, Any]:
    return _merge_defaults(PIPELINE_DEFAULTS, settings.get("pipeline_defaults"))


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
