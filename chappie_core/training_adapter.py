from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Dict, List, Optional
import json
import time

ROOT = Path(__file__).resolve().parents[1]

TRAINING_REPORT_NAME = "training_report.json"
TRAINING_EXPORT_NAME = "training_export.json"

ENGINE_MARKERS: Dict[str, List[str]] = {
    "stub": ["train_stub.json"],
    "transformers": ["train_transformers.json", "train_transformers_stub.json"],
    "nemo": ["train_nemo_stub.json"],
    "unsloth": [
        "adapter_config.json",
        "adapter_model.safetensors",
        "adapter_model.bin",
        "config.json",
    ],
}

COMMON_ARTIFACTS = {
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "model.safetensors",
    "pytorch_model.bin",
    "train_unsloth.json",
    "train_transformers.json",
    "train_transformers_stub.json",
    TRAINING_REPORT_NAME,
    TRAINING_EXPORT_NAME,
}


@dataclass(frozen=True)
class TrainingEngine:
    name: str
    script_path: Optional[Path]
    requires_gpu: bool
    description: str

    def available(self) -> bool:
        return bool(self.script_path and self.script_path.exists())


@dataclass(frozen=True)
class TrainingPlan:
    engine: str
    script_path: Path
    args: List[str]


@dataclass(frozen=True)
class TrainingStatus:
    engine: str
    output_dir: Path
    status: str
    artifacts: Dict[str, str]
    file_count: int
    total_bytes: int
    note: Optional[str] = None


def _default_engines(root: Path) -> Dict[str, TrainingEngine]:
    return {
        "stub": TrainingEngine(
            name="stub",
            script_path=root / "scripts" / "train_stub.py",
            requires_gpu=False,
            description="Lightweight stub trainer (no dependencies).",
        ),
        "unsloth": TrainingEngine(
            name="unsloth",
            script_path=root / "scripts" / "train_unsloth.py",
            requires_gpu=True,
            description="Unsloth trainer wrapper (GPU).",
        ),
        "transformers": TrainingEngine(
            name="transformers",
            script_path=root / "scripts" / "train_transformers.py",
            requires_gpu=True,
            description="Transformers trainer (GPU-first; dependencies required).",
        ),
        "nemo": TrainingEngine(
            name="nemo",
            script_path=root / "scripts" / "train_nemo_stub.py",
            requires_gpu=True,
            description="NVIDIA NeMo trainer (stub).",
        ),
    }


def list_engines(root: Optional[Path] = None) -> List[TrainingEngine]:
    registry = _default_engines(root or ROOT)
    return list(registry.values())


def resolve_engine(name: Optional[str], root: Optional[Path] = None) -> TrainingEngine:
    key = (name or "auto").strip().lower()
    registry = _default_engines(root or ROOT)
    if key in {"auto", ""}:
        preferred = registry.get("unsloth")
        if preferred and preferred.available():
            return preferred
        return registry["stub"]
    engine = registry.get(key)
    if not engine:
        raise ValueError(
            f"Unknown training engine '{name}'. "
            f"Choose one of: {', '.join(sorted(registry))}."
        )
    return engine


def build_training_plan(
    *,
    engine_name: Optional[str],
    dataset_path: Path,
    output_dir: Path,
    model_id: Optional[str] = None,
    extra_args: Optional[List[str]] = None,
    root: Optional[Path] = None,
) -> TrainingPlan:
    engine = resolve_engine(engine_name, root=root)
    if not engine.script_path:
        raise FileNotFoundError(f"Training engine '{engine.name}' has no script configured.")
    if not engine.script_path.exists():
        raise FileNotFoundError(f"Training script missing: {engine.script_path}")

    args: List[str] = ["--dataset", str(dataset_path), "--output-dir", str(output_dir)]
    if model_id:
        args.extend(["--model-id", model_id])
    if extra_args:
        args.extend(extra_args)
    return TrainingPlan(engine=engine.name, script_path=engine.script_path, args=args)


def _infer_engine_from_output(output_dir: Path) -> str:
    for engine, markers in ENGINE_MARKERS.items():
        for name in markers:
            if (output_dir / name).exists():
                return engine
    return "unknown"


def collect_training_status(
    output_dir: Path,
    *,
    engine_name: Optional[str] = None,
) -> TrainingStatus:
    output_dir = Path(output_dir)
    if not output_dir.exists():
        return TrainingStatus(
            engine=(engine_name or "unknown"),
            output_dir=output_dir,
            status="missing",
            artifacts={},
            file_count=0,
            total_bytes=0,
            note="Output directory missing.",
        )

    files = [path for path in output_dir.rglob("*") if path.is_file()]
    if not files:
        engine = engine_name or _infer_engine_from_output(output_dir)
        return TrainingStatus(
            engine=engine,
            output_dir=output_dir,
            status="empty",
            artifacts={},
            file_count=0,
            total_bytes=0,
            note="No files found in output directory.",
        )

    engine = engine_name or _infer_engine_from_output(output_dir)
    engine_report = _load_engine_report(output_dir)
    is_stub = any(path.name.endswith("_stub.json") for path in files)
    if isinstance(engine_report, dict) and str(engine_report.get("status") or "").lower() == "stub":
        is_stub = True
    known = set(COMMON_ARTIFACTS)
    for markers in ENGINE_MARKERS.values():
        known.update(markers)
    artifacts: Dict[str, str] = {}
    total_bytes = 0
    for path in files:
        total_bytes += path.stat().st_size
        if path.name in known:
            rel = str(path.relative_to(output_dir))
            artifacts[rel] = str(path)
    return TrainingStatus(
        engine=engine,
        output_dir=output_dir,
        status="stub" if is_stub else "ready",
        artifacts=artifacts,
        file_count=len(files),
        total_bytes=total_bytes,
        note=("Metadata-only stub output; no model weights were produced." if is_stub else None),
    )


def write_training_report(
    *,
    output_dir: Path,
    status: TrainingStatus,
    dataset_path: Optional[Path],
    model_id: Optional[str],
    args: Optional[List[str]],
    script_path: Optional[Path] = None,
    run_id: Optional[str] = None,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    dataset_stats = _dataset_stats(dataset_path)
    parsed_args = _parse_train_args(list(args or []))
    engine_report = _load_engine_report(output_dir)
    determinism = None
    seed = None
    if engine_report:
        determinism = engine_report.get("determinism")
        seed = engine_report.get("seed")
    if determinism is None:
        determinism = parsed_args.get("determinism")
    if seed is None:
        seed = parsed_args.get("seed")
    payload = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "engine": status.engine,
        "status": status.status,
        "output_dir": str(output_dir),
        "dataset_path": str(dataset_path) if dataset_path else None,
        "model_id": model_id,
        "script_path": str(script_path) if script_path else None,
        "args": list(args or []),
        "artifacts": status.artifacts,
        "file_count": status.file_count,
        "total_bytes": status.total_bytes,
        "note": status.note,
        "run_id": run_id,
        "determinism": determinism,
        "seed": seed,
        "train_args_parsed": parsed_args or None,
        "engine_report": engine_report,
    }
    if dataset_stats:
        payload.update(dataset_stats)
    if isinstance(parsed_args.get("curriculum_mode"), str):
        payload.setdefault("curriculum_mode", parsed_args.get("curriculum_mode"))
    if isinstance(parsed_args.get("curriculum_difficulty_order"), str):
        payload.setdefault(
            "curriculum_difficulty_order",
            parsed_args.get("curriculum_difficulty_order"),
        )
    if parsed_args.get("shuffle") is not None:
        payload.setdefault("shuffle", parsed_args.get("shuffle"))
    for key in (
        "min_text_chars",
        "dedup_text",
        "group_by_length",
        "attn_implementation",
        "sdpa_kernel",
        "enable_xformers",
        "max_seq_length",
        "batch_size",
        "grad_accum",
        "epochs",
        "learning_rate",
        "text_mode",
        "chat_template",
        "strip_source_excerpt",
        "dataloader_num_workers",
        "dataloader_pin_memory",
        "dataloader_persistent_workers",
    ):
        if key in parsed_args and key not in payload:
            payload[key] = parsed_args.get(key)
    report_path = output_dir / TRAINING_REPORT_NAME
    report_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    return report_path


def _dataset_stats(dataset_path: Optional[Path]) -> Dict[str, object]:
    if not dataset_path or not dataset_path.exists():
        return {}
    if dataset_path.is_dir():
        return {"dataset_error": "dataset_path_is_dir"}
    sha256 = hashlib.sha256()
    total_bytes = 0
    record_count = 0
    line_has_content = False
    try:
        with dataset_path.open("rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                sha256.update(chunk)
                for byte in chunk:
                    if byte == 10:  # \n
                        if line_has_content:
                            record_count += 1
                        line_has_content = False
                    elif not line_has_content and byte not in (9, 10, 13, 32):
                        line_has_content = True
        if line_has_content:
            record_count += 1
    except Exception as exc:
        return {"dataset_error": f"{type(exc).__name__}: {exc}"}
    return {
        "dataset_records": record_count,
        "dataset_bytes": total_bytes,
        "dataset_sha256": sha256.hexdigest(),
    }


def _load_engine_report(output_dir: Path) -> Optional[Dict[str, object]]:
    candidates = [
        "train_unsloth.json",
        "train_transformers.json",
        "train_transformers_stub.json",
        "train_stub.json",
        "train_nemo_stub.json",
    ]
    for name in candidates:
        path = output_dir / name
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if isinstance(payload, dict):
            payload["report_path"] = str(path)
            return payload
    return None


def _parse_train_args(args: List[str]) -> Dict[str, object]:
    parsed: Dict[str, object] = {}
    if not args:
        return parsed
    value_keys = {
        "determinism",
        "seed",
        "curriculum-mode",
        "curriculum-difficulty-order",
        "min-text-chars",
        "chat-template",
        "text-mode",
        "system-prompt",
        "attn-implementation",
        "sdpa-kernel",
        "max-seq-length",
        "batch-size",
        "grad-accum",
        "epochs",
        "learning-rate",
        "dataloader-num-workers",
    }
    bool_keys = {
        "dedup-text": True,
        "group-by-length": True,
        "strip-source-excerpt": True,
        "packing": True,
        "shuffle": True,
        "no-shuffle": False,
        "enable-xformers": True,
        "allow-download": True,
        "dataloader-pin-memory": True,
        "no-dataloader-pin-memory": False,
        "dataloader-persistent-workers": True,
        "no-dataloader-persistent-workers": False,
    }
    idx = 0
    while idx < len(args):
        raw = args[idx]
        if raw.startswith("--"):
            name_value = raw[2:]
            if "=" in name_value:
                key, value = name_value.split("=", 1)
                if key in value_keys:
                    parsed[key.replace("-", "_")] = value
                elif key in bool_keys:
                    parsed[key.replace("-", "_")] = value.lower() in {"1", "true", "yes", "on"}
                idx += 1
                continue
            if name_value in bool_keys:
                parsed[name_value.replace("-", "_")] = bool_keys[name_value]
                idx += 1
                continue
            if name_value in value_keys and idx + 1 < len(args):
                parsed[name_value.replace("-", "_")] = args[idx + 1]
                idx += 2
                continue
        idx += 1
    if "seed" in parsed:
        try:
            parsed["seed"] = int(parsed["seed"])
        except Exception:
            pass
    if "min_text_chars" in parsed:
        try:
            parsed["min_text_chars"] = int(parsed["min_text_chars"])
        except Exception:
            pass
    if "max_seq_length" in parsed:
        try:
            parsed["max_seq_length"] = int(parsed["max_seq_length"])
        except Exception:
            pass
    if "batch_size" in parsed:
        try:
            parsed["batch_size"] = int(parsed["batch_size"])
        except Exception:
            pass
    if "dataloader_num_workers" in parsed:
        try:
            parsed["dataloader_num_workers"] = int(parsed["dataloader_num_workers"])
        except Exception:
            pass
    if "grad_accum" in parsed:
        try:
            parsed["grad_accum"] = int(parsed["grad_accum"])
        except Exception:
            pass
    if "epochs" in parsed:
        try:
            parsed["epochs"] = int(parsed["epochs"])
        except Exception:
            pass
    if "learning_rate" in parsed:
        try:
            parsed["learning_rate"] = float(parsed["learning_rate"])
        except Exception:
            pass
    return parsed


def export_training_manifest(
    output_dir: Path,
    *,
    output_path: Optional[Path] = None,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_path or (output_dir / TRAINING_EXPORT_NAME)
    files = []
    def _hash_path(path: Path) -> str:
        sha256 = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                sha256.update(chunk)
        return sha256.hexdigest()

    for path in output_dir.rglob("*"):
        if not path.is_file():
            continue
        rel = str(path.relative_to(output_dir))
        stat = path.stat()
        files.append(
            {
                "path": rel,
                "bytes": stat.st_size,
                "mtime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stat.st_mtime)),
                "sha256": _hash_path(path),
            }
        )
    report_summary = None
    versions = None
    report_path = output_dir / TRAINING_REPORT_NAME
    if report_path.exists():
        try:
            report_payload = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:
            report_payload = None
        if isinstance(report_payload, dict):
            report_summary = {
                "path": str(report_path),
                "engine": report_payload.get("engine"),
                "status": report_payload.get("status"),
                "dataset_sha256": report_payload.get("dataset_sha256"),
                "dataset_records": report_payload.get("dataset_records"),
                "model_id": report_payload.get("model_id"),
                "determinism": report_payload.get("determinism"),
                "seed": report_payload.get("seed"),
                "args": report_payload.get("args"),
                "train_args_parsed": report_payload.get("train_args_parsed"),
                "engine_report": report_payload.get("engine_report"),
            }
            engine_report = report_payload.get("engine_report")
            if isinstance(engine_report, dict):
                versions = engine_report.get("versions")
    payload = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "output_dir": str(output_dir),
        "file_count": len(files),
        "files": files,
        "training_report": report_summary,
        "versions": versions,
    }
    manifest_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    return manifest_path
