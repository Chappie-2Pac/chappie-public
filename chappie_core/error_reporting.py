from __future__ import annotations

import json
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


DEFAULT_FATAL_LOG_PATH = Path("storage") / "errors" / "fatal_errors.jsonl"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_append_jsonl(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


@dataclass
class ErrorPolicy:
    name: str = "default"
    action: str = "record_only"
    max_retries: int = 0
    gpu_overload_limit: int = 3
    retry_steps: list[str] = field(default_factory=lambda: ["search", "download"])
    retry_backoff_seconds: float = 2.0
    retry_backoff_multiplier: float = 1.5

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "action": self.action,
            "max_retries": self.max_retries,
            "gpu_overload_limit": self.gpu_overload_limit,
            "retry_steps": list(self.retry_steps),
            "retry_backoff_seconds": self.retry_backoff_seconds,
            "retry_backoff_multiplier": self.retry_backoff_multiplier,
        }


@dataclass
class ErrorContext:
    run_id: Optional[str] = None
    mode: Optional[str] = None
    pipeline_step: Optional[str] = None
    pipeline_index: Optional[int] = None
    source: Optional[str] = None
    detail: Optional[str] = None
    tags: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {}
        if self.run_id:
            payload["run_id"] = self.run_id
        if self.mode:
            payload["mode"] = self.mode
        if self.pipeline_step:
            payload["pipeline_step"] = self.pipeline_step
        if self.pipeline_index is not None:
            payload["pipeline_index"] = self.pipeline_index
        if self.source:
            payload["source"] = self.source
        if self.detail:
            payload["detail"] = self.detail
        if self.tags:
            payload["tags"] = dict(self.tags)
        return payload


@dataclass
class FatalErrorEvent:
    error_id: str
    timestamp: str
    message: str
    error_type: str = "fatal"
    exception_type: Optional[str] = None
    exception: Optional[str] = None
    traceback: Optional[str] = None
    context: Dict[str, Any] = field(default_factory=dict)
    policy: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        payload = {
            "error_id": self.error_id,
            "timestamp": self.timestamp,
            "error_type": self.error_type,
            "message": self.message,
            "context": self.context,
            "policy": self.policy,
        }
        if self.exception_type:
            payload["exception_type"] = self.exception_type
        if self.exception:
            payload["exception"] = self.exception
        if self.traceback:
            payload["traceback"] = self.traceback
        return payload


class ErrorReporter:
    def __init__(
        self,
        log_path: Path = DEFAULT_FATAL_LOG_PATH,
        *,
        policy: Optional[ErrorPolicy] = None,
    ) -> None:
        self.log_path = Path(log_path)
        self.policy = policy or ErrorPolicy()

    def report_fatal(
        self,
        message: str,
        *,
        exc: Optional[BaseException] = None,
        context: Optional[ErrorContext] = None,
        error_type: str = "fatal",
    ) -> str:
        error_id = uuid.uuid4().hex
        tb_text = None
        exception_type = None
        exception_text = None
        if exc is not None:
            exception_type = exc.__class__.__name__
            exception_text = str(exc)
            tb_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        event = FatalErrorEvent(
            error_id=error_id,
            timestamp=_now_iso(),
            message=message,
            error_type=error_type,
            exception_type=exception_type,
            exception=exception_text,
            traceback=tb_text,
            context=context.to_dict() if context else {},
            policy=self.policy.to_dict(),
        )
        safe_append_jsonl(self.log_path, event.to_dict())
        return error_id
