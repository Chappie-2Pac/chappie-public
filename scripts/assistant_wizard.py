#!/usr/bin/env python3
"""
Interactive wizard to create and run assistant builder specs.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from chappie_core.settings_store import load_settings, parse_language_list


DIAGNOSTICS_STATE_PATH = Path("storage") / "diagnostics_state.json"
DIAGNOSTICS_FALLBACK_DIR = Path("storage") / "diagnostics"

ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Assistant builder spec wizard")
    parser.add_argument("--task", help="Task name for the spec")
    parser.add_argument(
        "--source",
        action="append",
        help="Source path to include (repeatable)",
    )
    parser.add_argument(
        "--output",
        help="Output path for the generated spec JSON",
    )
    parser.add_argument(
        "--run",
        action="store_true",
        help="Run assistant_builder after writing the spec",
    )
    parser.add_argument(
        "--print-summary",
        action="store_true",
        help="Print pipeline summary after running assistant_builder",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Use defaults without prompting",
    )
    return parser.parse_args()


def _prompt(question: str, default: Optional[str] = None) -> str:
    suffix = f" [{default}]" if default else ""
    response = input(f"{question}{suffix}: ").strip()
    return response or (default or "")


def _confirm(question: str, default: bool = False) -> bool:
    suffix = "Y/n" if default else "y/N"
    response = input(f"{question} ({suffix}): ").strip().lower()
    if not response:
        return default
    return response in {"y", "yes"}


def _parse_sources(values: List[str]) -> List[str]:
    sources = []
    for raw in values:
        parts = [item.strip() for item in raw.split(",") if item.strip()]
        sources.extend(parts)
    return sources


def _default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).replace(tzinfo=None).strftime("%Y%m%d_%H%M%S")
    target_dir = ROOT / "assistants" / "assistant_builder" / "generated"
    return target_dir / f"assistant_spec_{stamp}.json"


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
    return _confirm(question, default)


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
    return _prompt(question, default)


def _build_recommendations(report: dict) -> dict:
    if not report:
        return {}
    caps = report.get("capabilities", {})
    binaries = report.get("binaries", {})
    packages = report.get("packages", {})
    gpu = report.get("gpu", {})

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
        rec["enable_transcribe"] = {"value": False, "reason": reason}
    else:
        rec["enable_transcribe"] = {"value": True, "reason": "deps detected"}

    teach_ok = bool(caps.get("llm_transformers"))
    if not teach_ok:
        rec["enable_teach"] = {"value": False, "reason": "transformers/torch missing"}
    else:
        rec["enable_teach"] = {"value": True, "reason": "LLM deps detected"}

    if caps.get("llm_llama_cpp") and not teach_ok:
        rec["teach_provider"] = {"value": "llama_cpp", "reason": "llama-cli detected"}
    else:
        rec["teach_provider"] = {"value": "transformers", "reason": "default"}

    if caps.get("llm_quant_4bit"):
        rec["teach_quantization"] = {"value": "4bit", "reason": "4bit supported"}
    else:
        rec["teach_quantization"] = {"value": "none", "reason": "4bit not available"}

    memory_gb = gpu.get("memory_gb")
    if memory_gb:
        rec["teach_max_gpu"] = {"value": min(4.0, float(memory_gb)), "reason": "GPU memory detected"}
    else:
        rec["teach_max_gpu"] = {"value": 4.0, "reason": "default"}

    return rec


def _build_spec(args: argparse.Namespace) -> Dict[str, Any]:
    sources = args.source or []
    task = args.task
    default_languages = parse_language_list(load_settings().get("model_languages"))
    wizard_settings = _load_wizard_settings()
    report = _load_diagnostics_report()
    recommendations = _build_recommendations(report)

    if not args.yes:
        if not task:
            task = _prompt_with_recommendation(
                "Task name",
                "Assistant Builder Run",
                help_text="Name des Runs (z.B. 'Chappie Trainer').",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="task",
            )
        if not sources:
            raw = _prompt_with_recommendation(
                "Sources (comma separated)",
                str(Path.home() / "Downloads"),
                help_text="Pfad(e) zu Ordnern/Dateien, kommagetrennt.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="sources",
            )
            sources = [raw]
    else:
        task = task or "Assistant Builder Run"
        sources = sources or [str(Path.home() / "Downloads")]

    resolved_sources = _parse_sources(sources)
    if not resolved_sources:
        raise ValueError("At least one source path is required.")

    if not args.yes:
        lite_mode = _confirm_with_recommendation(
            "Use lite mode (no external scripts)",
            True,
            help_text="Lite = ohne externes data_curator Repo.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="lite_mode",
        )
        enable_transcribe = _confirm_with_recommendation(
            "Enable transcription/OCR",
            False,
            help_text="Erfordert ffmpeg + whisper/vosk und OCR Tools.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="enable_transcribe",
        )
        enable_teach = _confirm_with_recommendation(
            "Enable teach-LLM refinement",
            False,
            help_text="Teach-LLM benoetigt ein lokal geladenes LLM.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="enable_teach",
        )
        enable_quality = _confirm_with_recommendation(
            "Enable quality gate",
            False,
            help_text="Filtert zu kurze/langweilige Samples.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="enable_quality",
        )
        enable_curriculum = _confirm_with_recommendation(
            "Enable curriculum ordering",
            False,
            help_text="Sortiert Teaching-Units in Lernreihenfolge.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="enable_curriculum",
        )
        enable_eval = _confirm_with_recommendation(
            "Enable evaluation report",
            False,
            help_text="Erstellt Statistiken zur Datensatz-Qualitaet.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="enable_eval",
        )
        enable_rkc = _confirm_with_recommendation(
            "Enable RKC scoring",
            False,
            help_text="Fuehrt RKC-Scoring fuer Teaching-Units aus.",
            recommendations=recommendations,
            wizard_settings=wizard_settings,
            key="enable_rkc",
        )
    else:
        lite_mode = True
        enable_transcribe = False
        enable_teach = False
        enable_quality = False
        enable_curriculum = False
        enable_eval = False
        enable_rkc = False
        if wizard_settings.get("recommend", True):
            lite_mode = recommendations.get("lite_mode", {}).get("value", lite_mode)
            enable_transcribe = recommendations.get("enable_transcribe", {}).get(
                "value", enable_transcribe
            )
            enable_teach = recommendations.get("enable_teach", {}).get("value", enable_teach)

    pipeline: Dict[str, Any] = {
        "lite_mode": lite_mode,
        "auto_verify": True,
        "transcribe": enable_transcribe,
        "transcribe_engine": "auto",
        "transcribe_model": "small",
        "transcribe_device": "auto",
        "transcribe_ocr_pdf": enable_transcribe,
        "transcribe_ocr_lang": "eng",
        "teach_llm": {"enabled": False},
        "teach_quality": {"enabled": False},
        "curriculum": enable_curriculum,
        "quality": enable_quality,
        "evaluate": enable_eval,
        "rkc": enable_rkc,
        "train": {"mode": "stub"},
    }

    if enable_teach:
        provider = "transformers"
        model_id = "mistralai/Mistral-7B-Instruct-v0.3"
        quantization = "4bit"
        max_gpu_memory = 4
        if not args.yes:
            provider = _prompt_with_recommendation(
                "Teach LLM provider (transformers/llama_cpp)",
                provider,
                help_text="Transformers fuer HF Modelle, llama_cpp fuer GGUF.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="teach_provider",
            )
            model_id = _prompt_with_recommendation(
                "Teach LLM model id",
                model_id,
                help_text="Model-ID (HF Repo) oder lokaler Pfad.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="teach_model_id",
            )
            quantization = _prompt_with_recommendation(
                "Quantization (none/4bit/8bit)",
                quantization,
                help_text="4bit spart GPU RAM (bitsandbytes erforderlich).",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="teach_quantization",
            )
            max_gpu_memory = _prompt_with_recommendation(
                "Max GPU memory (GB)",
                str(max_gpu_memory),
                help_text="Limits fuer GPU Offload, z.B. 4.",
                recommendations=recommendations,
                wizard_settings=wizard_settings,
                key="teach_max_gpu",
            )
        elif wizard_settings.get("recommend", True):
            provider = str(recommendations.get("teach_provider", {}).get("value", provider))
            quantization = str(
                recommendations.get("teach_quantization", {}).get("value", quantization)
            )
            max_gpu_memory = recommendations.get("teach_max_gpu", {}).get("value", max_gpu_memory)
        pipeline["teach_llm"] = {
            "enabled": True,
            "provider": provider,
            "model_id": model_id,
            "quantization": quantization,
            "max_gpu_memory_gb": float(max_gpu_memory),
            "max_new_tokens": 256,
            "temperature": 0.2,
            "thinking_mode": "fast",
            "languages": default_languages,
            "max_units": 0,
        }
        pipeline["teach_quality"] = {"enabled": True, "max_output_ratio": 1.5}

    spec: Dict[str, Any] = {
        "name": task.lower().replace(" ", "_"),
        "task": task,
        "sources": resolved_sources,
        "pipeline": pipeline,
        "promotion": {
            "enabled": True,
            "min_quality_kept": 1,
            "min_eval_records": 1,
            "min_avg_chars": 120,
            "registry_path": "storage/models/registry.json",
            "promotions_path": "storage/models/promotions.json",
        },
    }
    return spec


def _write_spec(payload: Dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")


def _run_builder(spec_path: Path, print_summary: bool) -> int:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "assistant_builder.py"),
        "--spec",
        str(spec_path),
    ]
    if print_summary:
        cmd.append("--print-summary")
    return subprocess.call(cmd)


def main() -> None:
    args = parse_args()
    spec = _build_spec(args)
    output_path = Path(args.output) if args.output else _default_output_path()
    _write_spec(spec, output_path)
    print(f"[Wizard] Spec written to {output_path}")

    if args.run or (not args.yes and _confirm("Run assistant builder now?", False)):
        exit_code = _run_builder(output_path, args.print_summary)
        if exit_code != 0:
            raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
