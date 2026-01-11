from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from chappie_core.access_guard import ensure_access_guard
from chappie_core.settings_store import (
    SETTINGS_PATH,
    get_pipeline_defaults,
    load_settings,
    parse_language_list,
)

ROOT = Path(__file__).resolve().parents[1]
RUN_CHAPPIE = ROOT / "scripts" / "run_chappie.py"


DEFAULT_ALLOW_PATTERNS = [
    "*.pdf",
    "*.epub",
    "*.mobi",
    "*.txt",
    "*.md",
    "*.docx",
    "*.pptx",
    "*.html",
    "*.htm",
    "*.json",
    "*.csv",
    "*.tsv",
    "*.mp4",
    "*.mkv",
    "*.webm",
    "*.mp3",
    "*.wav",
    "*.m4a",
    "*.flac",
]

DEFAULT_DENY_PATTERNS = [
    "*__pycache__*",
    "*.tmp",
    "*.log",
]


TOPIC_KEYWORDS = {
    "python": "Python programming",
    "llm": "large language models",
    "ai": "artificial intelligence",
    "ki": "künstliche intelligenz",
    "machine learning": "machine learning",
    "deep learning": "deep learning",
    "data analysis": "data analysis",
    "datenanalyse": "data analysis",
}

NO_STT_PHRASES = {
    "ohne spracherkennung",
    "keine spracherkennung",
    "kein stt",
    "no speech recognition",
    "no stt",
    "text only",
    "nur text",
}

DIAGNOSTICS_STATE_PATH = Path("storage") / "diagnostics_state.json"
DIAGNOSTICS_FALLBACK_DIR = Path("storage") / "diagnostics"


def _make_run_id() -> str:
    timestamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    return f"{timestamp}_{uuid.uuid4().hex[:8]}"


def _pipeline_workspace_root() -> Path:
    settings = load_settings(SETTINGS_PATH)
    root = str(settings.get("pipeline_workspace_root") or "").strip()
    if not root:
        root = str(Path("storage") / "pipelines")
    return Path(root)


def _resolve_curator_root() -> Path:
    return ROOT / "custom-llm-lab" / "data_curator"


def _resolve_lite_mode(use_full_pipeline: bool, label: str) -> bool:
    if not use_full_pipeline:
        return True
    curator_root = _resolve_curator_root()
    if curator_root.exists():
        return False
    print(f"{label} data_curator fehlt. Lite-Mode aktiv: {curator_root}")
    return True


def _run_chappie_command(args: List[str]) -> None:
    cmd = [sys.executable, str(RUN_CHAPPIE)] + args
    subprocess.run(cmd, cwd=ROOT, check=True)


def _append_flag(args: List[str], flag: str, enabled: bool) -> None:
    if enabled:
        args.append(flag)


def _append_optional(args: List[str], flag: str, value: Optional[object]) -> None:
    if value is None:
        return
    text = str(value).strip()
    if text:
        args.extend([flag, text])


def _internet_enabled_for_provider(provider: Optional[str]) -> bool:
    value = str(provider or "").strip().lower()
    return value not in {"", "none"}


def _ensure_access_guard_for_provider(provider: Optional[str]) -> None:
    if not _internet_enabled_for_provider(provider):
        return
    settings = load_settings(SETTINGS_PATH)
    ensure_access_guard(settings=settings, internet_enabled=True)


def _append_int(args: List[str], flag: str, value: Optional[int]) -> None:
    if value is None:
        return
    try:
        args.extend([flag, str(int(value))])
    except (TypeError, ValueError):
        return


def _append_repeat(args: List[str], flag: str, values: List[object]) -> None:
    for value in values:
        _append_optional(args, flag, value)


def _base_pipeline_args(task: str, run_id: str, *, lite_mode: bool) -> List[str]:
    args = [
        "--mode",
        "llm-pipeline",
        "--pipeline-task",
        task,
        "--pipeline-run-id",
        run_id,
        "--no-run-settings",
    ]
    args.append("--pipeline-lite" if lite_mode else "--pipeline-full")
    return args


def _append_common_pipeline_flags(
    args: List[str],
    *,
    allow_patterns: List[str],
    deny_patterns: List[str],
    auto_verify: bool,
    transcribe_enabled: bool,
    transcribe_engine: str,
    transcribe_auto_language: bool,
    transcribe_language_map: Optional[str],
    transcribe_detect_model: Optional[str],
    transcribe_detect_seconds: Optional[int],
    transcribe_ocr: bool,
    transcribe_ocr_lang: Optional[str],
    transcribe_pdf_images: bool,
    quality_enabled: bool,
    quality_lang: Optional[str],
    quality_keywords_from_dataset: bool,
    quality_keyword_field: str,
    quality_keyword_min_hits: int,
    evaluation_enabled: bool,
    performance_preset: str,
    performance_large_run_threshold: int,
    rkc_enabled: Optional[bool] = None,
    training_script: Optional[Path] = None,
    training_model_id: Optional[str] = None,
) -> None:
    _append_flag(args, "--pipeline-auto-verify", auto_verify)
    _append_repeat(args, "--pipeline-allow", allow_patterns)
    _append_repeat(args, "--pipeline-deny", deny_patterns)

    if transcribe_enabled:
        args.append("--pipeline-transcribe")
        _append_optional(args, "--pipeline-transcribe-engine", transcribe_engine)
        _append_flag(args, "--pipeline-transcribe-auto-language", transcribe_auto_language)
        _append_optional(args, "--pipeline-transcribe-language-map", transcribe_language_map)
        _append_optional(args, "--pipeline-transcribe-detect-model", transcribe_detect_model)
        _append_int(args, "--pipeline-transcribe-detect-seconds", transcribe_detect_seconds)
        if transcribe_ocr:
            args.append("--pipeline-transcribe-ocr-pdf")
            _append_optional(args, "--pipeline-transcribe-ocr-lang", transcribe_ocr_lang)
        if transcribe_pdf_images:
            args.append("--pipeline-transcribe-pdf-images")

    if quality_enabled:
        args.append("--pipeline-quality")
        _append_optional(args, "--pipeline-quality-lang", quality_lang)
        if quality_keywords_from_dataset:
            args.append("--pipeline-quality-keywords-from-dataset")
            _append_optional(args, "--pipeline-quality-keyword-field", quality_keyword_field)
            _append_int(args, "--pipeline-quality-keyword-min-hits", quality_keyword_min_hits)

    if evaluation_enabled:
        args.append("--pipeline-evaluate")

    _append_optional(args, "--pipeline-performance-preset", performance_preset)
    _append_int(args, "--pipeline-performance-large-threshold", performance_large_run_threshold)

    if rkc_enabled is True:
        args.append("--pipeline-rkc")
    elif rkc_enabled is False:
        args.append("--pipeline-no-rkc")

    if training_script:
        _append_optional(args, "--pipeline-train-script", training_script)
    if training_model_id:
        _append_optional(args, "--pipeline-train-model-id", training_model_id)


def _append_search_provider_flags(
    args: List[str],
    *,
    provider: str,
    search_terms: List[str],
    searx_url: Optional[str],
    qb_url: Optional[str],
    qb_username: Optional[str],
    qb_password: Optional[str],
    qb_plugins: Optional[str] = None,
    qb_category: Optional[str] = None,
    archie_url: Optional[str],
    ftp_host: Optional[str],
    ftp_port: int,
    ftp_user: Optional[str],
    ftp_password: Optional[str],
    ftp_base_dir: str,
    ftp_max_depth: int,
    ftp_timeout: int,
    ftp_max_results: int,
    gopher_host: Optional[str],
    gopher_port: int,
    gopher_selector: str,
    gopher_timeout: int,
    gopher_max_results: int,
    veronica_host: Optional[str],
    veronica_port: int,
    veronica_selector: str,
    veronica_timeout: int,
    veronica_max_results: int,
    allow_torrents: bool,
) -> None:
    provider_name = (provider or "none").strip()
    if not provider_name:
        provider_name = "none"
    args.extend(["--pipeline-search-provider", provider_name])
    _append_repeat(args, "--pipeline-search-term", search_terms)

    _append_optional(args, "--searx-url", searx_url)
    _append_optional(args, "--qb-url", qb_url)
    _append_optional(args, "--qb-username", qb_username)
    _append_optional(args, "--qb-password", qb_password)
    _append_optional(args, "--qb-plugins", qb_plugins)
    _append_optional(args, "--qb-category", qb_category)
    _append_optional(args, "--archie-url", archie_url)
    _append_optional(args, "--ftp-host", ftp_host)
    _append_int(args, "--ftp-port", ftp_port)
    _append_optional(args, "--ftp-user", ftp_user)
    _append_optional(args, "--ftp-password", ftp_password)
    _append_optional(args, "--ftp-base-dir", ftp_base_dir)
    _append_int(args, "--ftp-max-depth", ftp_max_depth)
    _append_int(args, "--ftp-timeout", ftp_timeout)
    _append_int(args, "--ftp-max-results", ftp_max_results)
    _append_optional(args, "--gopher-host", gopher_host)
    _append_int(args, "--gopher-port", gopher_port)
    _append_optional(args, "--gopher-selector", gopher_selector)
    _append_int(args, "--gopher-timeout", gopher_timeout)
    _append_int(args, "--gopher-max-results", gopher_max_results)
    _append_optional(args, "--veronica-host", veronica_host)
    _append_int(args, "--veronica-port", veronica_port)
    _append_optional(args, "--veronica-selector", veronica_selector)
    _append_int(args, "--veronica-timeout", veronica_timeout)
    _append_int(args, "--veronica-max-results", veronica_max_results)
    _append_flag(args, "--pipeline-allow-torrents", allow_torrents)

def _default_languages() -> List[str]:
    settings = load_settings()
    return parse_language_list(settings.get("model_languages"))


def _default_performance_settings() -> tuple[str, int]:
    settings = load_settings()
    defaults = get_pipeline_defaults(settings)
    preset = str(defaults.get("performance_preset", "auto") or "auto").lower()
    if preset not in {"balanced", "max-performance", "auto"}:
        preset = "auto"
    threshold = defaults.get("performance_large_run_threshold", 200)
    if not isinstance(threshold, int):
        threshold = 200
    return preset, threshold


def _default_quality_keyword_settings() -> tuple[bool, str, int]:
    settings = load_settings()
    defaults = get_pipeline_defaults(settings)
    enabled = bool(defaults.get("quality_keywords_from_dataset", False))
    field = str(defaults.get("quality_keyword_field", "keywords") or "keywords").strip()
    if not field:
        field = "keywords"
    min_hits = defaults.get("quality_keyword_min_hits", 1)
    if not isinstance(min_hits, int):
        min_hits = 1
    return enabled, field, min_hits


@dataclass
class AssistantPlan:
    request: str
    task: str
    sources: List[Path]
    use_full_pipeline: bool = False
    topics: List[str] = field(default_factory=list)
    languages: List[str] = field(default_factory=_default_languages)
    include_internet: bool = False
    search_provider: str = "none"
    searx_url: Optional[str] = None
    qb_url: Optional[str] = None
    qb_username: Optional[str] = None
    qb_password: Optional[str] = None
    archie_url: Optional[str] = None
    ftp_host: Optional[str] = None
    ftp_port: int = 21
    ftp_user: Optional[str] = None
    ftp_password: Optional[str] = None
    ftp_base_dir: str = "/"
    ftp_max_depth: int = 3
    ftp_timeout: int = 20
    ftp_max_results: int = 200
    gopher_host: Optional[str] = None
    gopher_port: int = 70
    gopher_selector: str = ""
    gopher_timeout: int = 20
    gopher_max_results: int = 200
    veronica_host: Optional[str] = None
    veronica_port: int = 70
    veronica_selector: str = ""
    veronica_timeout: int = 20
    veronica_max_results: int = 200
    allow_torrents: bool = False
    use_inbox: bool = True
    inbox_dir: Optional[Path] = None
    allow_patterns: List[str] = field(default_factory=lambda: list(DEFAULT_ALLOW_PATTERNS))
    deny_patterns: List[str] = field(default_factory=lambda: list(DEFAULT_DENY_PATTERNS))
    transcribe_engine: str = "auto"
    transcribe_auto_language: bool = True
    transcribe_media: bool = True
    transcribe_language_map: Optional[str] = None
    transcribe_ocr: bool = True
    quality_lang: Optional[str] = "de,en"
    quality_keywords_from_dataset: bool = False
    quality_keyword_field: str = "keywords"
    quality_keyword_min_hits: int = 1
    performance_preset: str = "auto"
    performance_large_run_threshold: int = 200
    training_script: Optional[Path] = None
    training_model_id: Optional[str] = None
    auto_verify: bool = True


@dataclass
class HarvestPlan:
    task: str
    topics: List[str] = field(default_factory=list)
    search_terms: List[str] = field(default_factory=list)
    use_full_pipeline: bool = False
    search_provider: str = "none"
    searx_url: Optional[str] = None
    qb_url: Optional[str] = None
    qb_username: Optional[str] = None
    qb_password: Optional[str] = None
    qb_plugins: str = "all"
    qb_category: str = "all"
    archie_url: Optional[str] = None
    ftp_host: Optional[str] = None
    ftp_port: int = 21
    ftp_user: Optional[str] = None
    ftp_password: Optional[str] = None
    ftp_base_dir: str = "/"
    ftp_max_depth: int = 3
    ftp_timeout: int = 20
    ftp_max_results: int = 200
    gopher_host: Optional[str] = None
    gopher_port: int = 70
    gopher_selector: str = ""
    gopher_timeout: int = 20
    gopher_max_results: int = 200
    veronica_host: Optional[str] = None
    veronica_port: int = 70
    veronica_selector: str = ""
    veronica_timeout: int = 20
    veronica_max_results: int = 200
    allow_torrents: bool = False
    download_max_bytes: int = 50 * 1024 * 1024
    auto_verify: bool = True
    allow_patterns: List[str] = field(default_factory=lambda: list(DEFAULT_ALLOW_PATTERNS))
    deny_patterns: List[str] = field(default_factory=lambda: list(DEFAULT_DENY_PATTERNS))
    languages: List[str] = field(default_factory=_default_languages)
    transcribe_engine: str = "auto"
    transcribe_auto_language: bool = True
    transcribe_media: bool = True
    transcribe_language_map: Optional[str] = None
    transcribe_ocr: bool = True
    transcribe_pdf_images: bool = False
    quality_lang: Optional[str] = "de,en"
    quality_keywords_from_dataset: bool = False
    quality_keyword_field: str = "keywords"
    quality_keyword_min_hits: int = 1
    performance_preset: str = "auto"
    performance_large_run_threshold: int = 200
    rkc_enabled: bool = True
    rkc_require_human_review: bool = False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chappie Assistant")
    parser.add_argument("--request", help="Free-form request to infer a plan")
    parser.add_argument("--yes", action="store_true", help="Run without confirmation prompts")
    parser.add_argument("--dry-run", action="store_true", help="Print plan without running")
    parser.add_argument(
        "--full",
        action="store_true",
        help="Enable full pipeline (external data_curator scripts)",
    )
    parser.add_argument(
        "--delete-sources",
        action="store_true",
        help="After local processing, delete original source files (requires --yes or prompt)",
    )
    parser.add_argument(
        "--delete-inbox",
        action="store_true",
        help="After local processing, delete staged inbox files",
    )
    return parser.parse_args()


def _normalize_lang(value: str) -> str:
    return value.strip().lower().split("-")[0].split("_")[0]


TESSERACT_LANG_MAP = {
    "de": "deu",
    "en": "eng",
}


def _map_tesseract_langs(languages: List[str]) -> List[str]:
    mapped: List[str] = []
    for lang in languages:
        key = _normalize_lang(lang)
        mapped.append(TESSERACT_LANG_MAP.get(key, key))
    return mapped


def _infer_topics(text: str) -> List[str]:
    lowered = text.lower()
    topics = []
    for key, topic in TOPIC_KEYWORDS.items():
        if key in lowered:
            topics.append(topic)
    return sorted(set(topics))


def _parse_csv_list(raw: str) -> List[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _merge_topics(*groups: List[str]) -> List[str]:
    merged: List[str] = []
    for group in groups:
        for item in group:
            if item and item not in merged:
                merged.append(item)
    return merged


def _detect_vosk_models() -> dict[str, str]:
    root = Path("storage") / "models" / "vosk"
    mapping = {
        "de": root / "vosk-model-small-de-0.15",
        "en": root / "vosk-model-small-en-us-0.15",
    }
    available = {}
    for lang, path in mapping.items():
        if path.exists():
            available[lang] = str(path.resolve())
    return available


def _build_language_map(languages: List[str]) -> Optional[str]:
    vosk_models = _detect_vosk_models()
    entries = {}
    for lang in languages:
        key = _normalize_lang(lang)
        if key in vosk_models:
            entries[key] = {"engine": "vosk", "model": vosk_models[key]}
    if not entries:
        return None
    entries["default"] = {"engine": "vosk"}
    return json.dumps(entries, ensure_ascii=False)


def _remove_media_patterns(patterns: List[str]) -> List[str]:
    filtered: List[str] = []
    for pattern in patterns:
        lower = pattern.lower()
        if any(
            lower.endswith(ext)
            for ext in [".mp3", ".wav", ".m4a", ".flac", ".mp4", ".mkv", ".webm"]
        ):
            continue
        filtered.append(pattern)
    return filtered


def _request_disables_stt(text: str) -> bool:
    lowered = text.lower()
    return any(phrase in lowered for phrase in NO_STT_PHRASES)


def _load_diagnostics_report() -> dict:
    if DIAGNOSTICS_STATE_PATH.exists():
        try:
            state = json.loads(DIAGNOSTICS_STATE_PATH.read_text(encoding="utf-8"))
            report_path = (state.get("last_diagnostics") or {}).get("report_path")
            if report_path and Path(report_path).exists():
                return json.loads(Path(report_path).read_text(encoding="utf-8"))
        except Exception:
            pass
    if DIAGNOSTICS_FALLBACK_DIR.exists():
        candidates = sorted(DIAGNOSTICS_FALLBACK_DIR.glob("diagnostics_*.json"))
        if candidates:
            try:
                return json.loads(candidates[-1].read_text(encoding="utf-8"))
            except Exception:
                return {}
    return {}


def _load_wizard_settings() -> dict:
    settings = load_settings()
    return {
        "advanced_mode": bool(settings.get("advanced_mode", False)),
        "show_help": bool(settings.get("wizard_show_help", True)),
        "recommend": bool(settings.get("wizard_recommend", True)),
    }


def _wizard_help(text: str, *, show_help: bool) -> None:
    if show_help and text:
        print(f"[Help] {text}")


def _apply_recommendation(
    *,
    key: str,
    default: bool,
    recommendations: dict,
    wizard_settings: dict,
    question: str,
) -> Optional[bool]:
    if not wizard_settings.get("recommend", True):
        return None
    rec = recommendations.get(key)
    if rec is None:
        return None
    if not wizard_settings.get("advanced_mode", False):
        reason = rec.get("reason")
        if reason:
            print(f"[Wizard] Empfehlung fuer {question}: {rec['value']} ({reason})")
        else:
            print(f"[Wizard] Empfehlung fuer {question}: {rec['value']}")
        return rec["value"]
    return None


def _confirm_with_recommendation(
    question: str,
    default: bool,
    *,
    help_text: Optional[str],
    recommendations: dict,
    wizard_settings: dict,
    key: str,
) -> bool:
    locked = _apply_recommendation(
        key=key,
        default=default,
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        question=question,
    )
    if locked is not None:
        return locked
    _wizard_help(help_text or "", show_help=wizard_settings.get("show_help", True))
    rec = recommendations.get(key)
    if wizard_settings.get("recommend", True) and rec is not None:
        default = rec.get("value", default)
        reason = rec.get("reason")
        if reason:
            print(f"[Wizard] Empfehlung: {reason}")
    return confirm(question, default)


def _prompt_with_recommendation(
    question: str,
    default: Optional[str],
    *,
    help_text: Optional[str],
    recommendations: dict,
    wizard_settings: dict,
    key: str,
) -> str:
    if not wizard_settings.get("advanced_mode", False) and wizard_settings.get("recommend", True):
        rec = recommendations.get(key)
        if rec is not None:
            reason = rec.get("reason")
            if reason:
                print(f"[Wizard] Empfehlung fuer {question}: {rec['value']} ({reason})")
            else:
                print(f"[Wizard] Empfehlung fuer {question}: {rec['value']}")
            return str(rec["value"])
    _wizard_help(help_text or "", show_help=wizard_settings.get("show_help", True))
    rec = recommendations.get(key)
    if wizard_settings.get("recommend", True) and rec is not None:
        default = str(rec.get("value", default or ""))
        reason = rec.get("reason")
        if reason:
            print(f"[Wizard] Empfehlung: {reason}")
    return prompt(question, default)


def _build_recommendations(report: dict) -> dict:
    if not report:
        return {}
    caps = report.get("capabilities", {})
    binaries = report.get("binaries", {})
    packages = report.get("packages", {})

    rec: dict = {}
    transcribe_ok = bool(caps.get("transcribe_audio"))
    if not transcribe_ok:
        missing = []
        if not binaries.get("ffmpeg", {}).get("ok"):
            missing.append("ffmpeg")
        if not (
            packages.get("faster_whisper", {}).get("ok")
            or packages.get("whisper", {}).get("ok")
            or packages.get("vosk", {}).get("ok")
        ):
            missing.append("whisper/vosk")
        reason = "missing " + ", ".join(missing) if missing else "missing deps"
        rec["transcribe_media"] = {"value": False, "reason": reason}
    else:
        rec["transcribe_media"] = {"value": True, "reason": "deps detected"}

    ocr_ok = bool(caps.get("ocr_pdf"))
    if not ocr_ok:
        missing = []
        if not binaries.get("ocrmypdf", {}).get("ok"):
            missing.append("ocrmypdf")
        if not binaries.get("tesseract", {}).get("ok"):
            missing.append("tesseract")
        reason = "missing " + ", ".join(missing) if missing else "missing deps"
        rec["transcribe_ocr"] = {"value": False, "reason": reason}
    else:
        rec["transcribe_ocr"] = {"value": True, "reason": "deps detected"}

    return rec


def infer_plan_from_request(text: str) -> AssistantPlan:
    topics = _infer_topics(text)
    include_internet = "internet" in text.lower()
    task = "Downloads LLM Training"
    if topics:
        task = f"LLM Training ({', '.join(topics)})"
    plan = AssistantPlan(
        request=text,
        task=task,
        sources=[Path.home() / "Downloads"],
        topics=topics,
        include_internet=include_internet,
    )
    preset, threshold = _default_performance_settings()
    plan.performance_preset = preset
    plan.performance_large_run_threshold = threshold
    kw_enabled, kw_field, kw_min_hits = _default_quality_keyword_settings()
    plan.quality_keywords_from_dataset = kw_enabled
    plan.quality_keyword_field = kw_field
    plan.quality_keyword_min_hits = kw_min_hits
    if _request_disables_stt(text):
        plan.transcribe_media = False
        plan.allow_patterns = _remove_media_patterns(plan.allow_patterns)
    plan.transcribe_language_map = _build_language_map(plan.languages)
    if plan.transcribe_language_map and plan.transcribe_media:
        plan.transcribe_engine = "vosk"
    return plan


def prompt(question: str, default: Optional[str] = None) -> str:
    suffix = f" [{default}]" if default else ""
    response = input(f"{question}{suffix}: ").strip()
    if not response and default is not None:
        return default
    return response


def confirm(question: str, default: bool = False) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        response = input(f"{question} ({hint}): ").strip().lower()
        if not response:
            return default
        if response in {"y", "yes"}:
            return True
        if response in {"n", "no"}:
            return False


def interactive_plan(request: Optional[str]) -> AssistantPlan:
    wizard_settings = _load_wizard_settings()
    report = _load_diagnostics_report()
    recommendations = _build_recommendations(report)

    text = request or _prompt_with_recommendation(
        "Beschreibe dein Ziel",
        "Trainiere ein LLM aus Downloads",
        help_text="Kurz beschreiben, was kuratiert/trainiert werden soll.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="task",
    )
    plan = infer_plan_from_request(text)
    if _request_disables_stt(text):
        recommendations["transcribe_media"] = {"value": False, "reason": "user request"}
        recommendations["transcribe_ocr"] = {"value": False, "reason": "user request"}

    sources = _prompt_with_recommendation(
        "Quelle(n) (kommagetrennt)",
        str(plan.sources[0]),
        help_text="Pfad(e) zu Ordnern/Dateien. Mehrere Pfade mit Komma trennen.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="sources",
    )
    plan.sources = [Path(p.strip()) for p in sources.split(",") if p.strip()]

    languages = _prompt_with_recommendation(
        "Sprachen (kommagetrennt)",
        ",".join(plan.languages),
        help_text="Sprachen fuer Teaching-Units (z.B. de,en).",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="languages",
    )
    plan.languages = [_normalize_lang(lang) for lang in languages.split(",") if lang.strip()]
    plan.transcribe_language_map = _build_language_map(plan.languages)
    if plan.transcribe_language_map and plan.transcribe_media:
        plan.transcribe_engine = "vosk"
    available_langs = report.get("tesseract_languages") or []
    if available_langs:
        desired_langs = _map_tesseract_langs(plan.languages)
        if desired_langs and not set(desired_langs).intersection(set(available_langs)):
            recommendations["transcribe_ocr"] = {
                "value": False,
                "reason": "missing tesseract language data",
            }

    plan.transcribe_media = _confirm_with_recommendation(
        "Audio/Video transkribieren",
        plan.transcribe_media,
        help_text="Erfordert ffmpeg + whisper/vosk. Aktiviert automatische Transkription.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="transcribe_media",
    )
    if not plan.transcribe_media:
        plan.allow_patterns = _remove_media_patterns(plan.allow_patterns)
        plan.transcribe_engine = "auto"
    elif plan.transcribe_language_map:
        plan.transcribe_engine = "vosk"

    plan.transcribe_ocr = _confirm_with_recommendation(
        "OCR fuer PDFs aktivieren",
        plan.transcribe_ocr,
        help_text="OCR benoetigt ocrmypdf + tesseract.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="transcribe_ocr",
    )
    if plan.transcribe_ocr and not shutil.which("ocrmypdf"):
        if confirm("ocrmypdf fehlt. OCR fuer PDFs deaktivieren?", True):
            plan.transcribe_ocr = False

    if wizard_settings.get("advanced_mode", False):
        preset = _prompt_with_recommendation(
            "Performance Preset (auto/balanced/max-performance)",
            plan.performance_preset,
            help_text="Steuert Transcribe-Ausgabe (auto = per-file bei grossen Runs).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="performance_preset",
        ).lower()
        if preset in {"auto", "balanced", "max-performance"}:
            plan.performance_preset = preset
        threshold = _prompt_with_recommendation(
            "Large Run Threshold (records)",
            str(plan.performance_large_run_threshold),
            help_text="Schwellwert fuer auto->max-performance (Anzahl Eintraege).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="performance_threshold",
        )
        if threshold.isdigit():
            plan.performance_large_run_threshold = int(threshold)

    plan.use_inbox = _confirm_with_recommendation(
        "Inbox-Staging verwenden",
        True,
        help_text="Kopiert Eingaben in storage/inbox fuer sicheren Cleanup.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="use_inbox",
    )
    plan.include_internet = _confirm_with_recommendation(
        "Nach lokaler Aufbereitung Internet-Daten nutzen",
        plan.include_internet,
        help_text="Optional: zusaetzliche Quellen via Searx/DuckDuckGo/qBittorrent/FTP/Gopher.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="include_internet",
    )
    if plan.include_internet:
        provider = _prompt_with_recommendation(
            "Search-Provider (none/searxng/duckduckgo/qbittorrent/archie/ftp-auto/ftp/veronica/gopher)",
            "duckduckgo",
            help_text=(
                "none = offline, searxng = Web-Suche, duckduckgo = public Web-Suche, "
                "qbittorrent = Torrent-Suche, archie/veronica = Index-Suche, "
                "ftp-auto = Auto-Discovery, ftp/gopher = Server-Suche."
            ),
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="search_provider",
        ).lower()
        if provider not in {
            "none",
            "searxng",
            "duckduckgo",
            "openweb",
            "qbittorrent",
            "archie",
            "ftp-auto",
            "ftp",
            "veronica",
            "gopher",
        }:
            provider = "none"
        if provider == "ftp-auto":
            provider = "ftp-auto"
        plan.search_provider = provider
        if provider == "searxng":
            plan.searx_url = _prompt_with_recommendation(
                "SearxNG URL",
                "http://localhost:8080",
                help_text="URL deiner lokalen SearxNG Instanz.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="searx_url",
            )
        elif provider == "qbittorrent":
            plan.qb_url = _prompt_with_recommendation(
                "qBittorrent URL",
                "http://localhost:8080",
                help_text="qBittorrent Web API URL.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="qb_url",
            )
            plan.qb_username = _prompt_with_recommendation(
                "qBittorrent User",
                "",
                help_text="Benutzername fuer qBittorrent.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="qb_username",
            )
            plan.qb_password = _prompt_with_recommendation(
                "qBittorrent Password",
                "",
                help_text="Passwort fuer qBittorrent.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="qb_password",
            )
            plan.allow_torrents = _confirm_with_recommendation(
                "Torrents erlauben",
                True,
                help_text="Erlaubt den Download aus Torrent-Quellen.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="allow_torrents",
            )
        elif provider == "archie":
            plan.archie_url = _prompt_with_recommendation(
                "Archie URL",
                "",
                help_text="Optional: HTTP-URL mit {query} oder q= (leer = Web-Discovery).",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="archie_url",
            )
        elif provider == "ftp":
            plan.ftp_host = _prompt_with_recommendation(
                "FTP Host",
                "",
                help_text="FTP Server (z.B. ftp.example.com).",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="ftp_host",
            )
            plan.ftp_user = _prompt_with_recommendation(
                "FTP User (leer = anonymous)",
                "",
                help_text="Optionaler Login fuer FTP.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="ftp_user",
            )
            plan.ftp_password = _prompt_with_recommendation(
                "FTP Password (optional)",
                "",
                help_text="FTP Passwort (leer = anonymous@).",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="ftp_password",
            )
            plan.ftp_base_dir = _prompt_with_recommendation(
                "FTP Base Dir",
                plan.ftp_base_dir,
                help_text="Startverzeichnis (default: /).",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="ftp_base_dir",
            ) or "/"
            if wizard_settings.get("advanced_mode", False):
                value = _prompt_with_recommendation(
                    "FTP Max Depth",
                    str(plan.ftp_max_depth),
                    help_text="Maximale Verzeichnistiefe.",
                    recommendations=recommendations,
                    wizard_settings=wizard_settings,
                    key="ftp_max_depth",
                )
                if value.isdigit():
                    plan.ftp_max_depth = int(value)
                value = _prompt_with_recommendation(
                    "FTP Max Results",
                    str(plan.ftp_max_results),
                    help_text="Maximale Trefferzahl.",
                    recommendations=recommendations,
                    wizard_settings=wizard_settings,
                    key="ftp_max_results",
                )
                if value.isdigit():
                    plan.ftp_max_results = int(value)
        elif provider == "veronica":
            plan.veronica_host = _prompt_with_recommendation(
                "Veronica Host",
                "",
                help_text="Gopher-Index-Host (z.B. gopher.floodgap.com).",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="veronica_host",
            )
            plan.veronica_selector = _prompt_with_recommendation(
                "Veronica Selector",
                plan.veronica_selector,
                help_text="Type-7 Selector fuer Veronica (z.B. v2/vs).",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="veronica_selector",
            ) or ""
            if wizard_settings.get("advanced_mode", False):
                value = _prompt_with_recommendation(
                    "Veronica Max Results",
                    str(plan.veronica_max_results),
                    help_text="Maximale Trefferzahl.",
                    recommendations=recommendations,
                    wizard_settings=wizard_settings,
                    key="veronica_max_results",
                )
                if value.isdigit():
                    plan.veronica_max_results = int(value)
        elif provider == "gopher":
            plan.gopher_host = _prompt_with_recommendation(
                "Gopher Host",
                "",
                help_text="Gopher Server (z.B. gopher.floodgap.com).",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="gopher_host",
            )
            plan.gopher_selector = _prompt_with_recommendation(
                "Gopher Selector",
                plan.gopher_selector,
                help_text="Type-7 Selector oder Verzeichnis (leer = root).",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="gopher_selector",
            ) or ""
            if wizard_settings.get("advanced_mode", False):
                value = _prompt_with_recommendation(
                    "Gopher Max Results",
                    str(plan.gopher_max_results),
                    help_text="Maximale Trefferzahl.",
                    recommendations=recommendations,
                    wizard_settings=wizard_settings,
                    key="gopher_max_results",
                )
                if value.isdigit():
                    plan.gopher_max_results = int(value)

    model_id = _prompt_with_recommendation(
        "Base-Model-ID fuer Training (leer = spaeter)",
        "",
        help_text="Optional. Z.B. mistralai/Mistral-7B-Instruct-v0.3",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="training_model_id",
    )
    plan.training_model_id = model_id or None

    train_script = _prompt_with_recommendation(
        "Training-Script (leer = default train_unsloth.py)",
        str(Path("scripts") / "train_unsloth.py"),
        help_text="Pfad zu einem Trainingsskript. Default: scripts/train_unsloth.py",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="training_script",
    )
    plan.training_script = Path(train_script) if train_script else None

    return plan


def _format_mb(value: int) -> str:
    return str(max(1, int(value / (1024 * 1024))))


def interactive_harvest_plan() -> HarvestPlan:
    wizard_settings = _load_wizard_settings()
    report = _load_diagnostics_report()
    recommendations = _build_recommendations(report)

    curator_root = ROOT / "custom-llm-lab" / "data_curator"
    full_available = curator_root.exists()
    if not full_available:
        recommendations["use_full_pipeline"] = {
            "value": False,
            "reason": "custom-llm-lab fehlt im Projekt (custom-llm-lab/data_curator)",
        }

    task = _prompt_with_recommendation(
        "Harvest-Task",
        "Harvest: Informatik & LLMs",
        help_text="Kurzer Titel fuer den Run (z.B. Themenmix).",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="harvest_task",
    )
    topics_raw = _prompt_with_recommendation(
        "Themen (kommagetrennt)",
        "LLM, Python, Jetson",
        help_text="Oberthemen (z.B. LLM, Robotik, Jetson, Python).",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="harvest_topics",
    )
    extra_raw = _prompt_with_recommendation(
        "Zusatz-Keywords (optional)",
        "",
        help_text="Freie Keywords fuer die Suche (kommagetrennt).",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="harvest_keywords",
    )

    topics = _parse_csv_list(topics_raw)
    extras = _parse_csv_list(extra_raw)
    inferred = _infer_topics(" ".join(topics + extras))
    merged_topics = _merge_topics(topics, inferred)
    search_terms = _merge_topics(merged_topics, extras)
    if not search_terms:
        search_terms = [task]

    plan = HarvestPlan(task=task, topics=merged_topics, search_terms=search_terms)
    preset, threshold = _default_performance_settings()
    plan.performance_preset = preset
    plan.performance_large_run_threshold = threshold
    kw_enabled, kw_field, kw_min_hits = _default_quality_keyword_settings()
    plan.quality_keywords_from_dataset = kw_enabled
    plan.quality_keyword_field = kw_field
    plan.quality_keyword_min_hits = kw_min_hits
    plan.use_full_pipeline = _confirm_with_recommendation(
        "Full Pipeline verwenden",
        full_available,
        help_text="Full = externe data_curator Scripts. Lite = intern/leichtgewichtig.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="use_full_pipeline",
    )

    languages = _prompt_with_recommendation(
        "Sprachen (kommagetrennt)",
        ",".join(plan.languages),
        help_text="Sprachen fuer OCR/Transkription (z.B. de,en).",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="harvest_languages",
    )
    plan.languages = [_normalize_lang(lang) for lang in languages.split(",") if lang.strip()]
    plan.transcribe_language_map = _build_language_map(plan.languages)
    if plan.transcribe_language_map and plan.transcribe_media:
        plan.transcribe_engine = "vosk"

    available_langs = report.get("tesseract_languages") or []
    if available_langs:
        desired_langs = _map_tesseract_langs(plan.languages)
        if desired_langs and not set(desired_langs).intersection(set(available_langs)):
            recommendations["transcribe_ocr"] = {
                "value": False,
                "reason": "missing tesseract language data",
            }

    plan.transcribe_media = _confirm_with_recommendation(
        "Audio/Video transkribieren",
        plan.transcribe_media,
        help_text="Erfordert ffmpeg + whisper/vosk.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="transcribe_media",
    )
    if not plan.transcribe_media:
        plan.allow_patterns = _remove_media_patterns(plan.allow_patterns)
        plan.transcribe_engine = "auto"
    elif plan.transcribe_language_map:
        plan.transcribe_engine = "vosk"

    plan.transcribe_ocr = _confirm_with_recommendation(
        "OCR fuer PDFs aktivieren",
        plan.transcribe_ocr,
        help_text="OCR benoetigt ocrmypdf + tesseract.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="transcribe_ocr",
    )
    if plan.transcribe_ocr and not shutil.which("ocrmypdf"):
        if confirm("ocrmypdf fehlt. OCR fuer PDFs deaktivieren?", True):
            plan.transcribe_ocr = False

    if not shutil.which("pdfimages"):
        recommendations["transcribe_pdf_images"] = {
            "value": False,
            "reason": "pdfimages fehlt",
        }
    plan.transcribe_pdf_images = _confirm_with_recommendation(
        "PDF-Bilder extrahieren",
        plan.transcribe_pdf_images,
        help_text="Speichert PDF-Bilder + Platzhalter im Text (pdfimages).",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="transcribe_pdf_images",
    )

    if wizard_settings.get("advanced_mode", False):
        preset = _prompt_with_recommendation(
            "Performance Preset (auto/balanced/max-performance)",
            plan.performance_preset,
            help_text="Steuert Transcribe-Ausgabe (auto = per-file bei grossen Runs).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="performance_preset",
        ).lower()
        if preset in {"auto", "balanced", "max-performance"}:
            plan.performance_preset = preset
        threshold = _prompt_with_recommendation(
            "Large Run Threshold (records)",
            str(plan.performance_large_run_threshold),
            help_text="Schwellwert fuer auto->max-performance (Anzahl Eintraege).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="performance_threshold",
        )
        if threshold.isdigit():
            plan.performance_large_run_threshold = int(threshold)

    provider = _prompt_with_recommendation(
        "Search-Provider (searxng/duckduckgo/qbittorrent/archie/ftp-auto/ftp/veronica/gopher)",
        "duckduckgo",
        help_text=(
            "searxng = Web-Suche, duckduckgo = public Web-Suche, "
            "qbittorrent = Torrent-Suche, archie/veronica = Index-Suche, "
            "ftp-auto = Auto-Discovery, ftp/gopher = Server-Suche."
        ),
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="search_provider",
    ).lower()
    if provider not in {
        "searxng",
        "duckduckgo",
        "openweb",
        "qbittorrent",
        "archie",
        "ftp-auto",
        "ftp",
        "veronica",
        "gopher",
    }:
        provider = "none"
    if provider == "ftp-auto":
        provider = "ftp-auto"
    plan.search_provider = provider

    if provider == "searxng":
        plan.searx_url = _prompt_with_recommendation(
            "SearxNG URL",
            "http://localhost:8080",
            help_text="URL deiner lokalen SearxNG Instanz.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="searx_url",
        )
    elif provider == "qbittorrent":
        plan.qb_url = _prompt_with_recommendation(
            "qBittorrent URL",
            "http://localhost:8080",
            help_text="qBittorrent Web API URL.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="qb_url",
        )
        plan.qb_username = _prompt_with_recommendation(
            "qBittorrent User",
            "",
            help_text="Benutzername fuer qBittorrent.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="qb_username",
        )
        plan.qb_password = _prompt_with_recommendation(
            "qBittorrent Password",
            "",
            help_text="Passwort fuer qBittorrent.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="qb_password",
        )
        plan.allow_torrents = _confirm_with_recommendation(
            "Torrents erlauben",
            True,
            help_text="Erlaubt den Download aus Torrent-Quellen.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="allow_torrents",
        )
        if wizard_settings.get("advanced_mode", False):
            plan.qb_plugins = _prompt_with_recommendation(
                "qBittorrent Plugins",
                plan.qb_plugins,
                help_text="Kommagetrennte Plugin-Namen oder 'all'.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="qb_plugins",
            )
            plan.qb_category = _prompt_with_recommendation(
                "qBittorrent Category",
                plan.qb_category,
                help_text="Kategorie fuer Downloads (oder 'all').",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="qb_category",
            )
    elif provider == "archie":
        plan.archie_url = _prompt_with_recommendation(
            "Archie URL",
            "",
            help_text="Optional: HTTP-URL mit {query} oder q= (leer = Web-Discovery).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="archie_url",
        )
    elif provider == "ftp":
        plan.ftp_host = _prompt_with_recommendation(
            "FTP Host",
            "",
            help_text="FTP Server (z.B. ftp.example.com).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="ftp_host",
        )
        plan.ftp_user = _prompt_with_recommendation(
            "FTP User (leer = anonymous)",
            "",
            help_text="Optionaler Login fuer FTP.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="ftp_user",
        )
        plan.ftp_password = _prompt_with_recommendation(
            "FTP Password (optional)",
            "",
            help_text="FTP Passwort (leer = anonymous@).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="ftp_password",
        )
        plan.ftp_base_dir = _prompt_with_recommendation(
            "FTP Base Dir",
            plan.ftp_base_dir,
            help_text="Startverzeichnis (default: /).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="ftp_base_dir",
        ) or "/"
        if wizard_settings.get("advanced_mode", False):
            value = _prompt_with_recommendation(
                "FTP Max Depth",
                str(plan.ftp_max_depth),
                help_text="Maximale Verzeichnistiefe.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="ftp_max_depth",
            )
            if value.isdigit():
                plan.ftp_max_depth = int(value)
            value = _prompt_with_recommendation(
                "FTP Max Results",
                str(plan.ftp_max_results),
                help_text="Maximale Trefferzahl.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="ftp_max_results",
            )
            if value.isdigit():
                plan.ftp_max_results = int(value)
    elif provider == "veronica":
        plan.veronica_host = _prompt_with_recommendation(
            "Veronica Host",
            "",
            help_text="Gopher-Index-Host (z.B. gopher.floodgap.com).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="veronica_host",
        )
        plan.veronica_selector = _prompt_with_recommendation(
            "Veronica Selector",
            plan.veronica_selector,
            help_text="Type-7 Selector fuer Veronica (z.B. v2/vs).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="veronica_selector",
        ) or ""
        if wizard_settings.get("advanced_mode", False):
            value = _prompt_with_recommendation(
                "Veronica Max Results",
                str(plan.veronica_max_results),
                help_text="Maximale Trefferzahl.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="veronica_max_results",
            )
            if value.isdigit():
                plan.veronica_max_results = int(value)
    elif provider == "gopher":
        plan.gopher_host = _prompt_with_recommendation(
            "Gopher Host",
            "",
            help_text="Gopher Server (z.B. gopher.floodgap.com).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="gopher_host",
        )
        plan.gopher_selector = _prompt_with_recommendation(
            "Gopher Selector",
            plan.gopher_selector,
            help_text="Type-7 Selector oder Verzeichnis (leer = root).",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="gopher_selector",
        ) or ""
        if wizard_settings.get("advanced_mode", False):
            value = _prompt_with_recommendation(
                "Gopher Max Results",
                str(plan.gopher_max_results),
                help_text="Maximale Trefferzahl.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="gopher_max_results",
            )
            if value.isdigit():
                plan.gopher_max_results = int(value)

    download_mb = _prompt_with_recommendation(
        "Max Download-Groesse in MB",
        _format_mb(plan.download_max_bytes),
        help_text="Limit pro Datei (Default: 50MB).",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="download_max",
    )
    if download_mb.isdigit():
        plan.download_max_bytes = int(download_mb) * 1024 * 1024

    plan.auto_verify = _confirm_with_recommendation(
        "Auto-Verify aktivieren",
        plan.auto_verify,
        help_text="Automatische Verifikation nach Klassifikation.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="auto_verify",
    )
    plan.rkc_enabled = _confirm_with_recommendation(
        "RKC Gate aktivieren",
        plan.rkc_enabled,
        help_text="Bewertet Teaching-Units nach Qualitaet/Engineering-Wert.",
        recommendations=recommendations,
        wizard_settings=wizard_settings,
        key="rkc_enabled",
    )
    if wizard_settings.get("advanced_mode", False):
        plan.rkc_require_human_review = _confirm_with_recommendation(
            "RKC Human Review erzwingen",
            plan.rkc_require_human_review,
            help_text="Nur Units mit Human-Review gelten als bestaetigt.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="rkc_review",
        )

    return plan


def print_harvest_plan(plan: HarvestPlan) -> None:
    print("")
    print("Harvest-Plan")
    print(f"  Task: {plan.task}")
    print(f"  Topics: {', '.join(plan.topics) if plan.topics else 'none'}")
    print(f"  Search terms: {', '.join(plan.search_terms)}")
    print(f"  Provider: {plan.search_provider}")
    if plan.search_provider == "searxng":
        print(f"  Searx URL: {plan.searx_url or '-'}")
    if plan.search_provider == "qbittorrent":
        print(f"  qBittorrent URL: {plan.qb_url or '-'}")
        print(f"  qBittorrent Plugins: {plan.qb_plugins}")
        print(f"  qBittorrent Category: {plan.qb_category}")
    if plan.search_provider == "archie":
        print(f"  Archie URL: {plan.archie_url or '-'}")
    if plan.search_provider == "ftp":
        print(f"  FTP Host: {plan.ftp_host or '-'}")
        print(f"  FTP Port: {plan.ftp_port}")
        print(f"  FTP Base Dir: {plan.ftp_base_dir}")
        print(f"  FTP Max Depth: {plan.ftp_max_depth}")
        print(f"  FTP Max Results: {plan.ftp_max_results}")
    if plan.search_provider == "veronica":
        print(f"  Veronica Host: {plan.veronica_host or '-'}")
        print(f"  Veronica Port: {plan.veronica_port}")
        print(f"  Veronica Selector: {plan.veronica_selector or '-'}")
        print(f"  Veronica Max Results: {plan.veronica_max_results}")
    if plan.search_provider == "gopher":
        print(f"  Gopher Host: {plan.gopher_host or '-'}")
        print(f"  Gopher Port: {plan.gopher_port}")
        print(f"  Gopher Selector: {plan.gopher_selector or '-'}")
        print(f"  Gopher Max Results: {plan.gopher_max_results}")
    print(f"  Allow torrents: {plan.allow_torrents}")
    print(f"  Download max: {_format_mb(plan.download_max_bytes)} MB")
    print(f"  Full pipeline: {plan.use_full_pipeline}")
    print(f"  Transcribe media: {plan.transcribe_media}")
    print(f"  OCR PDFs: {plan.transcribe_ocr}")
    print(f"  PDF images: {plan.transcribe_pdf_images}")
    print(
        f"  Performance preset: {plan.performance_preset} "
        f"(threshold {plan.performance_large_run_threshold})"
    )
    print(
        f"  Quality keywords: {plan.quality_keywords_from_dataset} "
        f"(field {plan.quality_keyword_field}, min hits {plan.quality_keyword_min_hits})"
    )
    print(f"  RKC gate: {plan.rkc_enabled}")
    print(f"  Auto-verify: {plan.auto_verify}")


def run_harvest_pipeline(plan: HarvestPlan, run_id: Optional[str] = None) -> Optional[dict]:
    if plan.search_provider in {"none", "", None}:
        print("[Harvest] Kein Search-Provider konfiguriert.")
        return None
    _ensure_access_guard_for_provider(plan.search_provider)
    run_id = run_id or _make_run_id()
    lite_mode = _resolve_lite_mode(plan.use_full_pipeline, "[Harvest]")
    args = _base_pipeline_args(plan.task, run_id, lite_mode=lite_mode)
    _append_search_provider_flags(
        args,
        provider=plan.search_provider,
        search_terms=plan.search_terms,
        searx_url=plan.searx_url,
        qb_url=plan.qb_url,
        qb_username=plan.qb_username,
        qb_password=plan.qb_password,
        qb_plugins=plan.qb_plugins,
        qb_category=plan.qb_category,
        archie_url=plan.archie_url,
        ftp_host=plan.ftp_host,
        ftp_port=plan.ftp_port,
        ftp_user=plan.ftp_user,
        ftp_password=plan.ftp_password,
        ftp_base_dir=plan.ftp_base_dir,
        ftp_max_depth=plan.ftp_max_depth,
        ftp_timeout=plan.ftp_timeout,
        ftp_max_results=plan.ftp_max_results,
        gopher_host=plan.gopher_host,
        gopher_port=plan.gopher_port,
        gopher_selector=plan.gopher_selector,
        gopher_timeout=plan.gopher_timeout,
        gopher_max_results=plan.gopher_max_results,
        veronica_host=plan.veronica_host,
        veronica_port=plan.veronica_port,
        veronica_selector=plan.veronica_selector,
        veronica_timeout=plan.veronica_timeout,
        veronica_max_results=plan.veronica_max_results,
        allow_torrents=plan.allow_torrents,
    )
    args.append("--pipeline-download")
    args.append("--pipeline-download-search-results")
    _append_int(args, "--pipeline-download-max-bytes", plan.download_max_bytes)
    transcribe_enabled = plan.transcribe_media or plan.transcribe_ocr
    quality_enabled = True
    evaluation_enabled = True
    if lite_mode and not transcribe_enabled:
        quality_enabled = False
        evaluation_enabled = False
    _append_common_pipeline_flags(
        args,
        allow_patterns=list(plan.allow_patterns),
        deny_patterns=list(plan.deny_patterns),
        auto_verify=plan.auto_verify,
        transcribe_enabled=transcribe_enabled,
        transcribe_engine=plan.transcribe_engine,
        transcribe_auto_language=plan.transcribe_auto_language,
        transcribe_language_map=plan.transcribe_language_map,
        transcribe_detect_model=None,
        transcribe_detect_seconds=None,
        transcribe_ocr=plan.transcribe_ocr,
        transcribe_ocr_lang=None,
        transcribe_pdf_images=plan.transcribe_pdf_images,
        quality_enabled=quality_enabled,
        quality_lang=plan.quality_lang,
        quality_keywords_from_dataset=plan.quality_keywords_from_dataset,
        quality_keyword_field=plan.quality_keyword_field,
        quality_keyword_min_hits=plan.quality_keyword_min_hits,
        evaluation_enabled=evaluation_enabled,
        performance_preset=plan.performance_preset,
        performance_large_run_threshold=plan.performance_large_run_threshold,
        rkc_enabled=plan.rkc_enabled,
    )
    _run_chappie_command(args)
    workspace = _pipeline_workspace_root() / run_id
    return {"run_id": run_id, "workspace": str(workspace)}


def run_harvest_wizard() -> None:
    plan = interactive_harvest_plan()
    print_harvest_plan(plan)
    if not confirm("Plan ausfuehren", True):
        print("Abgebrochen.")
        return
    result = run_harvest_pipeline(plan)
    if result:
        print(f"[Harvest] Pipeline abgeschlossen: {result.get('workspace')}")


def print_plan(plan: AssistantPlan) -> None:
    print("\n[Assistant] Plan")
    print(f"  Task: {plan.task}")
    print(f"  Sources: {', '.join(str(p) for p in plan.sources)}")
    print(f"  Languages: {', '.join(plan.languages)}")
    print(f"  Topics: {', '.join(plan.topics) if plan.topics else 'none'}")
    print(f"  Inbox: {plan.use_inbox}")
    print(f"  Full pipeline: {plan.use_full_pipeline}")
    print(f"  Allow patterns: {', '.join(plan.allow_patterns)}")
    print(f"  Deny patterns: {', '.join(plan.deny_patterns)}")
    print(f"  Transcribe audio/video: {plan.transcribe_media}")
    print(f"  Transcribe auto-language: {plan.transcribe_auto_language}")
    if plan.transcribe_language_map:
        print(f"  Language map: {plan.transcribe_language_map}")
    print(f"  OCR PDFs: {plan.transcribe_ocr}")
    print(
        f"  Performance preset: {plan.performance_preset} "
        f"(threshold {plan.performance_large_run_threshold})"
    )
    print(f"  Quality lang: {plan.quality_lang}")
    print(
        f"  Quality keywords: {plan.quality_keywords_from_dataset} "
        f"(field {plan.quality_keyword_field}, min hits {plan.quality_keyword_min_hits})"
    )
    print(f"  Training script: {plan.training_script or 'scripts/train_unsloth.py'}")
    if plan.training_model_id:
        print(f"  Training model id: {plan.training_model_id}")
    print(f"  Internet after local: {plan.include_internet}")
    if plan.include_internet:
        print(f"  Search provider: {plan.search_provider}")
        if plan.searx_url:
            print(f"  Searx URL: {plan.searx_url}")
        if plan.qb_url:
            print(f"  qBittorrent URL: {plan.qb_url}")
        if plan.search_provider == "archie":
            print(f"  Archie URL: {plan.archie_url or '-'}")
        if plan.search_provider == "ftp":
            print(f"  FTP Host: {plan.ftp_host or '-'}")
            print(f"  FTP Base Dir: {plan.ftp_base_dir}")
        if plan.search_provider == "veronica":
            print(f"  Veronica Host: {plan.veronica_host or '-'}")
            print(f"  Veronica Selector: {plan.veronica_selector or '-'}")
        if plan.search_provider == "gopher":
            print(f"  Gopher Host: {plan.gopher_host or '-'}")
            print(f"  Gopher Selector: {plan.gopher_selector or '-'}")


def stage_inbox(plan: AssistantPlan, inbox_dir: Path) -> None:
    cmd = [
        sys.executable,
        str(Path("scripts") / "curation_inbox.py"),
        "--inbox",
        str(inbox_dir),
    ]
    for source in plan.sources:
        cmd.extend(["--source", str(source)])
    for pattern in plan.allow_patterns:
        cmd.extend(["--allow", pattern])
    for pattern in plan.deny_patterns:
        cmd.extend(["--deny", pattern])
    subprocess.run(cmd, check=True)


def cleanup_inbox(
    manifest_path: Path,
    *,
    delete_sources: bool,
    delete_inbox: bool,
    dry_run: bool,
) -> None:
    cmd = [
        sys.executable,
        str(Path("scripts") / "cleanup_sources.py"),
        "--manifest",
        str(manifest_path),
    ]
    if delete_sources:
        cmd.append("--delete-sources")
    if delete_inbox:
        cmd.append("--delete-inbox")
    if dry_run:
        cmd.append("--dry-run")
    else:
        cmd.append("--confirm")
    subprocess.run(cmd, check=True)


def run_local_pipeline(plan: AssistantPlan, inbox_dir: Optional[Path], run_id: str) -> dict:
    lite_mode = _resolve_lite_mode(plan.use_full_pipeline, "[Assistant]")
    args = _base_pipeline_args(plan.task, run_id, lite_mode=lite_mode)
    args.extend(["--pipeline-search-provider", "none"])
    _append_repeat(args, "--pipeline-source", [str(p) for p in plan.sources])
    if inbox_dir:
        _append_optional(args, "--pipeline-inbox", inbox_dir)
        args.append("--pipeline-inbox-only")
    transcribe_enabled = plan.transcribe_media or plan.transcribe_ocr
    quality_enabled = True
    evaluation_enabled = True
    if lite_mode and not transcribe_enabled:
        quality_enabled = False
        evaluation_enabled = False
    _append_common_pipeline_flags(
        args,
        allow_patterns=list(plan.allow_patterns),
        deny_patterns=list(plan.deny_patterns),
        auto_verify=plan.auto_verify,
        transcribe_enabled=transcribe_enabled,
        transcribe_engine=plan.transcribe_engine,
        transcribe_auto_language=plan.transcribe_auto_language,
        transcribe_language_map=plan.transcribe_language_map,
        transcribe_detect_model="tiny",
        transcribe_detect_seconds=30,
        transcribe_ocr=plan.transcribe_ocr,
        transcribe_ocr_lang="deu",
        transcribe_pdf_images=False,
        quality_enabled=quality_enabled,
        quality_lang=plan.quality_lang,
        quality_keywords_from_dataset=plan.quality_keywords_from_dataset,
        quality_keyword_field=plan.quality_keyword_field,
        quality_keyword_min_hits=plan.quality_keyword_min_hits,
        evaluation_enabled=evaluation_enabled,
        performance_preset=plan.performance_preset,
        performance_large_run_threshold=plan.performance_large_run_threshold,
        training_script=plan.training_script,
        training_model_id=plan.training_model_id,
    )
    _run_chappie_command(args)
    workspace = _pipeline_workspace_root() / run_id
    return {"run_id": run_id, "workspace": str(workspace)}


def run_internet_pipeline(plan: AssistantPlan, run_id: str) -> Optional[dict]:
    if plan.search_provider in {"none", "", None}:
        return None

    _ensure_access_guard_for_provider(plan.search_provider)
    search_terms = plan.topics if plan.topics else ([plan.request] if plan.request else [])
    lite_mode = _resolve_lite_mode(plan.use_full_pipeline, "[Internet]")
    args = _base_pipeline_args(f"{plan.task} (internet)", run_id, lite_mode=lite_mode)
    _append_search_provider_flags(
        args,
        provider=plan.search_provider,
        search_terms=search_terms,
        searx_url=plan.searx_url,
        qb_url=plan.qb_url,
        qb_username=plan.qb_username,
        qb_password=plan.qb_password,
        qb_plugins=None,
        qb_category=None,
        archie_url=plan.archie_url,
        ftp_host=plan.ftp_host,
        ftp_port=plan.ftp_port,
        ftp_user=plan.ftp_user,
        ftp_password=plan.ftp_password,
        ftp_base_dir=plan.ftp_base_dir,
        ftp_max_depth=plan.ftp_max_depth,
        ftp_timeout=plan.ftp_timeout,
        ftp_max_results=plan.ftp_max_results,
        gopher_host=plan.gopher_host,
        gopher_port=plan.gopher_port,
        gopher_selector=plan.gopher_selector,
        gopher_timeout=plan.gopher_timeout,
        gopher_max_results=plan.gopher_max_results,
        veronica_host=plan.veronica_host,
        veronica_port=plan.veronica_port,
        veronica_selector=plan.veronica_selector,
        veronica_timeout=plan.veronica_timeout,
        veronica_max_results=plan.veronica_max_results,
        allow_torrents=plan.allow_torrents,
    )
    args.append("--pipeline-download")
    args.append("--pipeline-download-search-results")
    transcribe_enabled = plan.transcribe_media or plan.transcribe_ocr
    quality_enabled = True
    evaluation_enabled = True
    if lite_mode and not transcribe_enabled:
        quality_enabled = False
        evaluation_enabled = False
    _append_common_pipeline_flags(
        args,
        allow_patterns=list(plan.allow_patterns),
        deny_patterns=list(plan.deny_patterns),
        auto_verify=plan.auto_verify,
        transcribe_enabled=transcribe_enabled,
        transcribe_engine=plan.transcribe_engine,
        transcribe_auto_language=plan.transcribe_auto_language,
        transcribe_language_map=plan.transcribe_language_map,
        transcribe_detect_model=None,
        transcribe_detect_seconds=None,
        transcribe_ocr=plan.transcribe_ocr,
        transcribe_ocr_lang=None,
        transcribe_pdf_images=False,
        quality_enabled=quality_enabled,
        quality_lang=plan.quality_lang,
        quality_keywords_from_dataset=plan.quality_keywords_from_dataset,
        quality_keyword_field=plan.quality_keyword_field,
        quality_keyword_min_hits=plan.quality_keyword_min_hits,
        evaluation_enabled=evaluation_enabled,
        performance_preset=plan.performance_preset,
        performance_large_run_threshold=plan.performance_large_run_threshold,
        training_script=plan.training_script,
        training_model_id=plan.training_model_id,
    )
    _run_chappie_command(args)
    workspace = _pipeline_workspace_root() / run_id
    return {"run_id": run_id, "workspace": str(workspace)}


def run_assistant(
    request: Optional[str],
    *,
    auto_confirm: bool,
    dry_run: bool,
    delete_sources: bool,
    delete_inbox: bool,
    full_pipeline: bool,
) -> None:
    plan = interactive_plan(request) if not auto_confirm else infer_plan_from_request(request or "")
    if not plan.request:
        plan.request = request or "LLM Training"
    if full_pipeline:
        plan.use_full_pipeline = True

    if plan.transcribe_ocr and not shutil.which("ocrmypdf"):
        plan.transcribe_ocr = False
        print("[Assistant] ocrmypdf fehlt. OCR fuer PDFs deaktiviert.")

    if plan.transcribe_media and plan.transcribe_engine == "vosk":
        if not plan.transcribe_language_map and not os.environ.get("VOSK_MODEL_PATH"):
            plan.transcribe_media = False
            plan.allow_patterns = _remove_media_patterns(plan.allow_patterns)
            print("[Assistant] Kein Vosk-Modell gefunden. Audio/Video wird ignoriert.")

    run_id = _make_run_id()
    inbox_dir = Path("storage") / "inbox" / run_id if plan.use_inbox else None
    if inbox_dir:
        plan.inbox_dir = inbox_dir

    print_plan(plan)
    if dry_run:
        return
    if not auto_confirm and not confirm("Plan ausfuehren", True):
        print("Abgebrochen.")
        return

    if inbox_dir:
        stage_inbox(plan, inbox_dir)

    result = run_local_pipeline(plan, inbox_dir, run_id)
    print(f"[Assistant] Pipeline abgeschlossen: {result.get('workspace')}")

    manifest_path = None
    if inbox_dir:
        manifest_path = inbox_dir / "inbox_manifest.json"

    if manifest_path and manifest_path.exists():
        if auto_confirm:
            if delete_sources or delete_inbox:
                cleanup_inbox(
                    manifest_path,
                    delete_sources=delete_sources,
                    delete_inbox=delete_inbox,
                    dry_run=False,
                )
        else:
            if delete_sources or delete_inbox:
                if confirm("Quellen aus dem Inbox-Manifest loeschen?", False):
                    cleanup_inbox(
                        manifest_path,
                        delete_sources=delete_sources,
                        delete_inbox=delete_inbox,
                        dry_run=False,
                    )
            else:
                if confirm("Quellen aus dem Inbox-Manifest loeschen?", False):
                    cleanup_inbox(
                        manifest_path,
                        delete_sources=True,
                        delete_inbox=True,
                        dry_run=False,
                    )

    if plan.include_internet:
        internet_run_id = _make_run_id()
        internet_result = run_internet_pipeline(plan, internet_run_id)
        if internet_result:
            print(f"[Assistant] Internet-Pipeline abgeschlossen: {internet_result.get('workspace')}")
        else:
            print("[Assistant] Internet-Schritt uebersprungen (kein Provider konfiguriert).")
    print("[Assistant] Hinweis: Loeschaktionen erfolgen nicht automatisch.")


def main() -> None:
    args = parse_args()
    run_assistant(
        args.request,
        auto_confirm=args.yes,
        dry_run=args.dry_run,
        delete_sources=args.delete_sources,
        delete_inbox=args.delete_inbox or args.delete_sources,
        full_pipeline=args.full,
    )
