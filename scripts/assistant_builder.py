#!/usr/bin/env python3
"""
Assistant Builder Loop

Runs the data curation pipeline from a JSON spec, evaluates results,
and optionally promotes the run into a lightweight registry.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from artifacts.artifact import Artifact
from artifacts.persistence import save_artifact
from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec


DEFAULT_PROMOTIONS_PATH = Path("storage") / "models" / "promotions.json"
DEFAULT_REGISTRY_PATH = Path("storage") / "models" / "registry.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the assistant builder loop from a JSON spec.")
    parser.add_argument("--spec", required=True, help="Path to assistant builder spec JSON")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved spec and exit")
    parser.add_argument("--print-summary", action="store_true", help="Print pipeline summary JSON")
    parser.add_argument(
        "--iterations",
        type=int,
        default=1,
        help="Number of loop iterations (default: 1)",
    )
    parser.add_argument(
        "--sleep",
        type=int,
        default=0,
        help="Seconds to sleep between iterations",
    )
    parser.add_argument(
        "--loop-output",
        help="Write loop summary JSON to this path",
    )
    return parser.parse_args()


def _load_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Spec must be a JSON object.")
    return payload


def _ensure_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)]


def _resolve_sources(raw: Any) -> List[str]:
    sources = _ensure_list(raw)
    if not sources:
        raise ValueError("Spec must include at least one source path.")
    return sources


def _resolve_languages(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        parts = [item.strip() for item in value.split(",") if item.strip()]
        return parts or ["de", "en"]
    return ["de", "en"]


def _build_pipeline_spec(payload: Dict[str, Any]) -> PipelineSpec:
    task = str(payload.get("task") or payload.get("name") or "Assistant Builder Run")
    sources = _resolve_sources(payload.get("sources"))

    pipeline_cfg = payload.get("pipeline") or {}
    if not isinstance(pipeline_cfg, dict):
        raise ValueError("pipeline must be an object.")

    spec = PipelineSpec(task=task, sources=sources)
    spec.lite_mode = bool(pipeline_cfg.get("lite_mode", True))
    spec.manifest_enabled = bool(pipeline_cfg.get("manifest", True))
    spec.auto_verify = bool(pipeline_cfg.get("auto_verify", True))
    spec.allow_patterns = _ensure_list(pipeline_cfg.get("allow"))
    spec.deny_patterns = _ensure_list(pipeline_cfg.get("deny"))

    inbox = pipeline_cfg.get("inbox_dir")
    if inbox:
        spec.inbox_dir = Path(str(inbox))
        spec.inbox_only = bool(pipeline_cfg.get("inbox_only", True))

    spec.transcribe_enabled = bool(pipeline_cfg.get("transcribe", False))
    spec.transcribe_engine = str(pipeline_cfg.get("transcribe_engine", "auto"))
    spec.transcribe_model = str(pipeline_cfg.get("transcribe_model", "small"))
    spec.transcribe_device = str(pipeline_cfg.get("transcribe_device", "auto"))
    spec.transcribe_ocr_pdf = bool(pipeline_cfg.get("transcribe_ocr_pdf", False))
    spec.transcribe_ocr_lang = str(pipeline_cfg.get("transcribe_ocr_lang", "eng"))
    spec.transcribe_ocr_tessdata = pipeline_cfg.get("transcribe_ocr_tessdata")

    teach_cfg = pipeline_cfg.get("teach_llm") or {}
    if teach_cfg and not isinstance(teach_cfg, dict):
        raise ValueError("pipeline.teach_llm must be an object when provided.")
    spec.teach_llm_enabled = bool(teach_cfg.get("enabled", False))
    if spec.teach_llm_enabled:
        spec.teach_llm_provider = str(teach_cfg.get("provider") or "transformers")
        spec.teach_llm_model_id = teach_cfg.get("model_id")
        spec.teach_llm_model_path = teach_cfg.get("model_path")
        spec.teach_llm_quantization = str(teach_cfg.get("quantization", "none"))
        spec.teach_llm_max_gpu_memory_gb = teach_cfg.get("max_gpu_memory_gb")
        spec.teach_llm_max_new_tokens = int(teach_cfg.get("max_new_tokens", 512))
        spec.teach_llm_temperature = float(teach_cfg.get("temperature", 0.2))
        spec.teach_llm_thinking_mode = str(teach_cfg.get("thinking_mode", "fast"))
        spec.teach_llm_languages = _resolve_languages(teach_cfg.get("languages"))
        spec.teach_llm_max_units = int(teach_cfg.get("max_units", 0))
        spec.teach_llm_boost_mode = str(teach_cfg.get("boost_mode", "auto"))
        spec.teach_llm_boost_use_llm = bool(teach_cfg.get("boost_use_llm", False))
        spec.teach_llm_boost_language = teach_cfg.get("boost_language")

    teach_quality = pipeline_cfg.get("teach_quality") or {}
    if teach_quality and not isinstance(teach_quality, dict):
        raise ValueError("pipeline.teach_quality must be an object when provided.")
    spec.teach_quality_enabled = bool(teach_quality.get("enabled", False))
    if teach_quality.get("preset"):
        spec.teach_quality_preset = str(teach_quality.get("preset"))
    if "max_output_ratio" in teach_quality:
        spec.teach_quality_max_output_ratio = float(teach_quality["max_output_ratio"])

    spec.curriculum_enabled = bool(pipeline_cfg.get("curriculum", False))
    spec.quality_enabled = bool(pipeline_cfg.get("quality", False))
    spec.evaluation_enabled = bool(pipeline_cfg.get("evaluate", False))
    spec.rkc_enabled = bool(pipeline_cfg.get("rkc", False))

    train_cfg = pipeline_cfg.get("train") or {}
    if train_cfg and not isinstance(train_cfg, dict):
        raise ValueError("pipeline.train must be an object when provided.")
    mode = str(train_cfg.get("mode", "stub")).lower()
    if mode == "stub":
        spec.training_script = ROOT / "scripts" / "train_stub.py"
    elif mode == "real":
        spec.training_script = None
    else:
        raise ValueError("pipeline.train.mode must be 'stub' or 'real'.")
    spec.training_model_id = train_cfg.get("model_id")
    output_dir = train_cfg.get("output_dir")
    if output_dir:
        spec.training_output_dir = Path(str(output_dir))
    extra_args = train_cfg.get("extra_args")
    if extra_args:
        spec.training_extra_args = _ensure_list(extra_args)

    return spec


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _load_registry(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    return payload if isinstance(payload, list) else []


def _save_registry(path: Path, entries: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")


def _update_promotions(path: Path, entry: Dict[str, Any]) -> None:
    payload = _load_registry(path)
    payload.append(entry)
    _save_registry(path, payload)


def _mark_registry_promoted(registry_path: Path, run_id: str, promotion: Dict[str, Any]) -> None:
    entries = _load_registry(registry_path)
    updated = False
    for entry in entries:
        if entry.get("run_id") == run_id:
            entry["promoted"] = promotion.get("passed", False)
            entry["promotion"] = promotion
            updated = True
            break
    if updated:
        _save_registry(registry_path, entries)


def _evaluate_promotion(
    workspace: Path,
    run_id: str,
    task: str,
    config: Dict[str, Any],
) -> Dict[str, Any]:
    promotion_cfg = config.get("promotion") or {}
    enabled = bool(promotion_cfg.get("enabled", True))
    if not enabled:
        return {"enabled": False, "passed": False}

    min_quality_kept = int(promotion_cfg.get("min_quality_kept", 1))
    min_eval_records = int(promotion_cfg.get("min_eval_records", 1))
    min_avg_chars = int(promotion_cfg.get("min_avg_chars", 120))
    allow_if_no_eval = bool(promotion_cfg.get("allow_if_no_eval", False))

    quality_report = _read_json(workspace / "quality_report.json") or {}
    eval_report = _read_json(workspace / "eval_report.json") or {}

    quality_kept = int(quality_report.get("kept") or 0)
    eval_records = int(eval_report.get("records") or 0)
    avg_chars = float(eval_report.get("avg_chars") or 0)

    passed = quality_kept >= min_quality_kept
    if eval_report:
        passed = passed and eval_records >= min_eval_records and avg_chars >= min_avg_chars
    else:
        passed = passed and allow_if_no_eval

    return {
        "enabled": True,
        "passed": passed,
        "run_id": run_id,
        "task": task,
        "quality_kept": quality_kept,
        "eval_records": eval_records,
        "avg_chars": avg_chars,
        "thresholds": {
            "min_quality_kept": min_quality_kept,
            "min_eval_records": min_eval_records,
            "min_avg_chars": min_avg_chars,
            "allow_if_no_eval": allow_if_no_eval,
        },
    }


def main() -> None:
    args = parse_args()
    spec_path = Path(args.spec)
    payload = _load_json(spec_path)
    spec_template = _build_pipeline_spec(payload)

    if args.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    iterations = max(1, int(args.iterations or 1))
    loop_report = []

    for idx in range(iterations):
        spec = copy.deepcopy(spec_template)
        spec.run_id = None
        pipeline = DataCurationPipeline(spec)
        result = pipeline.run()

        workspace = Path(result["workspace"])
        summary_path = workspace / "pipeline_summary.json"
        if args.print_summary and summary_path.exists():
            print(summary_path.read_text(encoding="utf-8"))

        promotion = _evaluate_promotion(workspace, result["run_id"], spec.task, payload)
        if promotion.get("enabled"):
            promotions_path = Path(
                payload.get("promotion", {}).get("promotions_path") or DEFAULT_PROMOTIONS_PATH
            )
            _update_promotions(promotions_path, promotion)
            registry_path = Path(
                payload.get("promotion", {}).get("registry_path") or DEFAULT_REGISTRY_PATH
            )
            _mark_registry_promoted(registry_path, result["run_id"], promotion)

        loop_report.append(
            {
                "iteration": idx + 1,
                "run_id": result["run_id"],
                "task": spec.task,
                "workspace": str(workspace),
                "pipeline_summary": str(summary_path) if summary_path.exists() else None,
                "promotion": promotion,
            }
        )

        if args.sleep and idx < iterations - 1:
            time.sleep(max(0, int(args.sleep)))

    if args.loop_output:
        output_path = Path(args.loop_output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(loop_report, ensure_ascii=False, indent=2), encoding="utf-8")

    artifact_type = "assistant_builder_report"
    content: dict[str, object]
    if iterations > 1:
        artifact_type = "assistant_builder_loop_report"
        content = {
            "iterations": iterations,
            "runs": loop_report,
        }
    else:
        content = loop_report[0] if loop_report else {}

    artifact = Artifact(
        artifact_type=artifact_type,
        content=content,
        source="assistant_builder",
        metadata={"spec_path": str(spec_path)},
    )
    save_artifact(artifact)


if __name__ == "__main__":
    main()
