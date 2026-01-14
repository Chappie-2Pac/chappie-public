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
            description="Transformers trainer (not wired yet).",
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
        return registry["stub"]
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
        status="ready",
        artifacts=artifacts,
        file_count=len(files),
        total_bytes=total_bytes,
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
    }
    if dataset_stats:
        payload.update(dataset_stats)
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


def export_training_manifest(
    output_dir: Path,
    *,
    output_path: Optional[Path] = None,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_path or (output_dir / TRAINING_EXPORT_NAME)
    files = []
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
            }
        )
    payload = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "output_dir": str(output_dir),
        "file_count": len(files),
        "files": files,
    }
    manifest_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    return manifest_path
