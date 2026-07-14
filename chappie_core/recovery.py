from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from chappie_core.config import ChappieConfig


RECOVERY_STATE_PATH = Path("storage") / "recovery_state.json"
CAPSULE_DIR = Path("storage") / "capsules"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")


def _config_signature(config: ChappieConfig) -> Dict[str, Any]:
    llm = config.llm
    return {
        "llm_provider": llm.provider,
        "llm_model_id": llm.model_id,
        "llm_model_path": llm.model_path,
        "llm_device": llm.device,
        "llm_quantization": llm.quantization,
        "llm_context_length": llm.context_length,
        "llm_gpu_layers": llm.gpu_layers,
        "llm_threads": llm.threads,
        "llm_max_new_tokens": llm.max_new_tokens,
        "llm_temperature": llm.temperature,
        "rkc_enabled": config.rkc.enabled,
    }


@dataclass
class CoreCapsule:
    capsule_id: str
    created_at: str
    config_signature: Dict[str, Any]

    @classmethod
    def from_config(cls, config: ChappieConfig) -> "CoreCapsule":
        signature = _config_signature(config)
        digest = hashlib.sha1(json.dumps(signature, sort_keys=True).encode("utf-8")).hexdigest()
        return cls(capsule_id=digest[:12], created_at=_now_iso(), config_signature=signature)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "capsule_id": self.capsule_id,
            "created_at": self.created_at,
            "config_signature": self.config_signature,
        }


@dataclass
class RecoveryState:
    last_error_id: Optional[str] = None
    gpu_overload_count: int = 0
    keep_in_ram: bool = False
    last_run_id: Optional[str] = None
    last_pipeline_step: Optional[str] = None
    last_pipeline_index: Optional[int] = None
    updated_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "last_error_id": self.last_error_id,
            "gpu_overload_count": self.gpu_overload_count,
            "keep_in_ram": self.keep_in_ram,
            "last_run_id": self.last_run_id,
            "last_pipeline_step": self.last_pipeline_step,
            "last_pipeline_index": self.last_pipeline_index,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "RecoveryState":
        return cls(
            last_error_id=payload.get("last_error_id"),
            gpu_overload_count=int(payload.get("gpu_overload_count", 0) or 0),
            keep_in_ram=bool(payload.get("keep_in_ram", False)),
            last_run_id=payload.get("last_run_id"),
            last_pipeline_step=payload.get("last_pipeline_step"),
            last_pipeline_index=payload.get("last_pipeline_index"),
            updated_at=payload.get("updated_at") or _now_iso(),
        )


class CapsuleStore:
    def __init__(self, root: Path = CAPSULE_DIR) -> None:
        self.root = Path(root)

    def save(self, capsule: CoreCapsule) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / f"capsule_{capsule.capsule_id}.json"
        _safe_write_json(path, capsule.to_dict())
        return path

    def load(self, capsule_id: str) -> Optional[CoreCapsule]:
        path = self.root / f"capsule_{capsule_id}.json"
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        return CoreCapsule(
            capsule_id=payload.get("capsule_id", capsule_id),
            created_at=payload.get("created_at") or _now_iso(),
            config_signature=payload.get("config_signature") or {},
        )


class RecoveryManager:
    def __init__(
        self,
        *,
        state_path: Path = RECOVERY_STATE_PATH,
        capsule_store: Optional[CapsuleStore] = None,
        gpu_overload_limit: int = 3,
    ) -> None:
        self.state_path = Path(state_path)
        self.capsule_store = capsule_store or CapsuleStore()
        self.gpu_overload_limit = gpu_overload_limit
        self.state = self._load_state()

    def _load_state(self) -> RecoveryState:
        if not self.state_path.exists():
            return RecoveryState()
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return RecoveryState()
        if not isinstance(payload, dict):
            return RecoveryState()
        return RecoveryState.from_dict(payload)

    def save(self) -> None:
        self.state.updated_at = _now_iso()
        _safe_write_json(self.state_path, self.state.to_dict())

    def record_pipeline_progress(self, *, run_id: str, step: str, index: int) -> None:
        self.state.last_run_id = run_id
        self.state.last_pipeline_step = step
        self.state.last_pipeline_index = index
        self.save()

    def record_fatal(
        self,
        *,
        error_id: Optional[str],
        run_id: Optional[str] = None,
        step: Optional[str] = None,
        index: Optional[int] = None,
        gpu_overload: bool = False,
    ) -> None:
        self.state.last_error_id = error_id
        if run_id:
            self.state.last_run_id = run_id
        if step:
            self.state.last_pipeline_step = step
        if index is not None:
            self.state.last_pipeline_index = index
        if gpu_overload:
            self.state.gpu_overload_count += 1
            if self.state.gpu_overload_count >= self.gpu_overload_limit:
                self.state.keep_in_ram = True
        self.save()

    def reset_gpu_overload(self) -> None:
        self.state.gpu_overload_count = 0
        self.state.keep_in_ram = False
        self.save()


def is_gpu_overload_error(message: str) -> bool:
    lowered = (message or "").lower()
    patterns = [
        "cuda out of memory",
        "cublas",
        "cudnn",
        "gpu out of memory",
        "out of memory",
        "cuda error",
    ]
    return any(pattern in lowered for pattern in patterns)
