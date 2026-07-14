#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.pipeline_builder import (
    PIPELINE_TEMPLATES,
    PipelineBuilder,
    PipelineTemplate,
)
from chappie_core.settings_store import (
    PIPELINE_DEFAULTS,
    SETTINGS_PATH,
    get_pipeline_defaults,
    get_pipeline_presets,
    load_settings,
)


ENUM_CHOICES = {
    "mode": {"lite", "full"},
    "transcribe_engine": {"auto", "faster-whisper", "whisper", "vosk"},
    "transcribe_device": {"auto", "cpu", "cuda"},
    "transcribe_quality_preset": {"auto", "balanced", "high-accuracy", "max-accuracy"},
    "transcribe_subtitle_policy": {"off", "prefer", "require"},
    "transcribe_ocr_engine": {"tesseract", "easyocr"},
    "transcribe_ocr_policy": {"off", "fallback", "heuristic", "force"},
    "fast_transcribe_preextract_hwaccel": {"auto", "none", "cuda"},
    "chunk_engine": {"python", "rust"},
    "dedup_engine": {"python", "rust"},
    "performance_preset": {"balanced", "max-performance", "auto"},
    "train_engine": {"auto", "stub", "unsloth", "transformers", "nemo"},
    "teach_quality_preset": {"small", "default", "strict"},
    "teach_llm_thinking_mode": {"fast", "adaptive", "deep"},
    "teach_llm_boost_mode": {"off", "safe", "full", "auto"},
}

LIST_KEYS = {"train_args", "transcribe_language_order", "scan_languages"}

TYPE_OVERRIDES = {
    "train_args": (list, str),
    "transcribe_language_order": (list, str),
    "scan_languages": (list, str),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Package and validate pipeline presets/templates.")
    parser.add_argument(
        "--settings",
        default=str(SETTINGS_PATH),
        help="Path to settings.json (default: storage/settings.json).",
    )
    parser.add_argument(
        "--preset",
        action="append",
        help="Preset name to include (repeatable, supports comma-separated).",
    )
    parser.add_argument(
        "--output",
        help="Write bundle JSON to this path (default: stdout).",
    )
    parser.add_argument(
        "--no-templates",
        action="store_true",
        help="Exclude pipeline templates from the bundle.",
    )
    parser.add_argument(
        "--no-defaults",
        action="store_true",
        help="Exclude pipeline defaults from the bundle.",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate presets and exit without writing bundle output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on warnings as well as errors.",
    )
    return parser.parse_args()


def _template_preview(template: PipelineTemplate, builder: PipelineBuilder) -> Dict[str, object]:
    request = template.default_request or template.title or template.key
    proposal = builder.build(
        request,
        template=template.key,
        sources=template.default_sources,
        search_terms=template.default_search_terms,
    )
    plan = proposal.recommended
    steps: List[str] = []
    for idx, token in enumerate(plan.args):
        if token == "--pipeline-step" and idx + 1 < len(plan.args):
            steps.append(plan.args[idx + 1])
    return {
        "command": plan.cli_command(),
        "args": plan.args,
        "steps": steps,
        "features": plan.features,
        "reasons": plan.reasons,
        "warnings": plan.warnings,
    }


def _serialize_template(template: PipelineTemplate, builder: PipelineBuilder) -> Dict[str, Any]:
    return {
        "key": template.key,
        "title": template.title,
        "description": template.description,
        "default_request": template.default_request,
        "default_mode": template.default_mode,
        "default_search_terms": list(template.default_search_terms),
        "default_sources": list(template.default_sources),
        "feature_overrides": dict(template.feature_overrides),
        "step_overrides": list(template.step_overrides),
        "extra_args": list(template.extra_args),
        "preview": _template_preview(template, builder),
    }


def _parse_preset_list(values: List[str] | None) -> List[str]:
    names: List[str] = []
    for raw in values or []:
        if not raw:
            continue
        parts = [item.strip() for item in str(raw).split(",")]
        names.extend([item for item in parts if item])
    return names


def _validate_presets(presets: Dict[str, Any], allowed_keys: set[str]) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    default_types = {
        key: type(value) for key, value in PIPELINE_DEFAULTS.items() if value is not None
    }

    for name, payload in presets.items():
        if not isinstance(payload, dict):
            errors.append(f"{name}: preset payload must be a dict.")
            continue
        for key, value in payload.items():
            if key not in allowed_keys:
                warnings.append(f"{name}: unknown key '{key}'.")
                continue

            expected_types = TYPE_OVERRIDES.get(key)
            if expected_types and not isinstance(value, expected_types):
                errors.append(
                    f"{name}: key '{key}' expects {expected_types}, got {type(value).__name__}."
                )
                continue

            expected = default_types.get(key)
            if expected is bool and not isinstance(value, bool):
                errors.append(
                    f"{name}: key '{key}' expects bool, got {type(value).__name__}."
                )
            elif expected in {int, float}:
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    errors.append(
                        f"{name}: key '{key}' expects number, got {type(value).__name__}."
                    )
            elif expected is list and not isinstance(value, list):
                errors.append(
                    f"{name}: key '{key}' expects list, got {type(value).__name__}."
                )
            elif expected is str and not isinstance(value, str):
                errors.append(
                    f"{name}: key '{key}' expects string, got {type(value).__name__}."
                )

            if key in LIST_KEYS and isinstance(value, list):
                for idx, item in enumerate(value):
                    if not isinstance(item, str):
                        errors.append(
                            f"{name}: key '{key}' item {idx} must be string, got {type(item).__name__}."
                        )
                    elif not item.strip():
                        warnings.append(f"{name}: key '{key}' item {idx} is empty.")
                    elif key == "train_args" and not item.strip().startswith("--"):
                        warnings.append(
                            f"{name}: key '{key}' item {idx} does not start with '--'."
                        )

            if key in ENUM_CHOICES:
                if isinstance(value, str):
                    normalized = value.strip().lower()
                    if normalized and normalized not in ENUM_CHOICES[key]:
                        errors.append(
                            f"{name}: key '{key}' value '{value}' not in {sorted(ENUM_CHOICES[key])}."
                        )
                else:
                    errors.append(
                        f"{name}: key '{key}' expects string enum, got {type(value).__name__}."
                    )

    return errors, warnings


def _print_summary(errors: List[str], warnings: List[str]) -> None:
    print("Template Packager Validation")
    print(f"Errors: {len(errors)} | Warnings: {len(warnings)}")
    for item in errors:
        print(f"- ERROR: {item}")
    for item in warnings:
        print(f"- WARN: {item}")


def main() -> int:
    args = parse_args()
    settings_path = Path(args.settings)
    settings = load_settings(settings_path)
    builder = PipelineBuilder(settings=settings if isinstance(settings, dict) else {})

    presets = get_pipeline_presets(settings)
    preset_names = _parse_preset_list(args.preset)
    missing_presets: List[str] = []
    if preset_names:
        filtered: Dict[str, Any] = {}
        for name in preset_names:
            payload = presets.get(name)
            if payload is None:
                missing_presets.append(name)
                continue
            filtered[name] = payload
        presets = filtered

    allowed_keys = set(PIPELINE_DEFAULTS.keys())
    errors, warnings = _validate_presets(presets, allowed_keys)
    for name in missing_presets:
        errors.append(f"preset '{name}' not found.")

    if args.validate_only:
        _print_summary(errors, warnings)
    else:
        bundle: Dict[str, Any] = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "settings_path": str(settings_path),
            "pipeline_preset_default": settings.get("pipeline_preset_default"),
            "presets": presets,
            "validation": {"errors": errors, "warnings": warnings},
        }
        if not args.no_defaults:
            bundle["defaults"] = get_pipeline_defaults(settings, preset=[])
        if not args.no_templates:
            bundle["templates"] = [_serialize_template(item, builder) for item in PIPELINE_TEMPLATES]

        payload = json.dumps(bundle, ensure_ascii=True, indent=2)
        if args.output:
            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(payload, encoding="utf-8")
        else:
            print(payload)

    if errors:
        return 1
    if warnings and args.strict:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
