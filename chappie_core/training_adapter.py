from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]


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
