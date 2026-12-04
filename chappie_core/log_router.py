from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional


DEFAULT_LOG_DIR = Path("storage") / "logs"


def _append_jsonl(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=True) + "\n")


def _append_line(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line.rstrip() + "\n")


def log_security_event(payload: Dict[str, Any], path: Optional[Path] = None) -> None:
    target = path or (DEFAULT_LOG_DIR / "security_events.jsonl")
    payload.setdefault("timestamp", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    _append_jsonl(target, payload)


def format_pipeline_event(event: Dict[str, Any]) -> Optional[str]:
    event_type = str(event.get("event") or "")
    stamp = event.get("timestamp", "")
    run_id = event.get("run_id", "")
    if event_type == "pipeline_start":
        task = event.get("task", "")
        resume = event.get("resume")
        resume_text = " resume=true" if resume else ""
        return f"{stamp} [pipeline_start] run_id={run_id} task={task}{resume_text}"
    if event_type == "step_start":
        step = event.get("step", "")
        index = event.get("step_index", "")
        return f"{stamp} [step_start] run_id={run_id} step={step} idx={index}"
    if event_type == "step_skip":
        step = event.get("step", "")
        index = event.get("step_index", "")
        reason = event.get("skip_reason", "")
        reason_text = f" reason={reason}" if reason else ""
        return f"{stamp} [step_skip] run_id={run_id} step={step} idx={index}{reason_text}"
    if event_type == "step_end":
        step = event.get("step", "")
        index = event.get("step_index", "")
        duration = event.get("duration_seconds", "")
        return f"{stamp} [step_end] run_id={run_id} step={step} idx={index} sec={duration}"
    if event_type == "step_retry":
        step = event.get("step", "")
        index = event.get("step_index", "")
        attempt = event.get("attempt", "")
        return f"{stamp} [step_retry] run_id={run_id} step={step} idx={index} attempt={attempt}"
    if event_type == "pipeline_error":
        step = event.get("step", "")
        error_id = event.get("error_id", "")
        detail = event.get("error", "")
        return f"{stamp} [pipeline_error] run_id={run_id} step={step} error_id={error_id} {detail}"
    if event_type == "pipeline_resume":
        return f"{stamp} [pipeline_resume] run_id={run_id}"
    if event_type == "pipeline_complete":
        return f"{stamp} [pipeline_complete] run_id={run_id}"
    return None


def format_llm_interface_event(event: Dict[str, Any]) -> Optional[str]:
    event_type = str(event.get("event") or "")
    stamp = event.get("timestamp", "")
    run_id = event.get("run_id", "")
    if event_type == "llm_interface_start":
        return f"{stamp} [llm_start] run_id={run_id}"
    if event_type == "llm_interface_step":
        step = event.get("step", "")
        duration = event.get("duration_seconds", "")
        return f"{stamp} [llm_step] run_id={run_id} step={step} sec={duration}"
    if event_type == "llm_interface_end":
        status = event.get("status", "")
        return f"{stamp} [llm_end] run_id={run_id} status={status}"
    if event_type == "llm_interface_error":
        detail = event.get("error", "")
        return f"{stamp} [llm_error] run_id={run_id} {detail}"
    return None


class LogRouter:
    def __init__(
        self,
        *,
        human_log_path: Optional[Path] = None,
        security_log_path: Optional[Path] = None,
    ) -> None:
        self.human_log_path = human_log_path or (DEFAULT_LOG_DIR / "human_summary.log")
        self.security_log_path = security_log_path or (DEFAULT_LOG_DIR / "security_events.jsonl")

    @classmethod
    def from_settings(cls, settings: Dict[str, Any]) -> "LogRouter":
        paths = settings.get("log_paths") or {}
        human = paths.get("human_summary")
        security = paths.get("security_events")
        human_path = Path(human) if human else None
        security_path = Path(security) if security else None
        return cls(human_log_path=human_path, security_log_path=security_path)

    def handle_pipeline_event(self, event: Dict[str, Any]) -> None:
        line = format_pipeline_event(event)
        if not line:
            return
        _append_line(self.human_log_path, line)

    def handle_event(self, event: Dict[str, Any]) -> None:
        line = format_pipeline_event(event)
        if not line:
            line = format_llm_interface_event(event)
        if not line:
            return
        _append_line(self.human_log_path, line)

    def log_security(self, payload: Dict[str, Any]) -> None:
        log_security_event(payload, path=self.security_log_path)


def compose_event_callbacks(*callbacks: Optional[Callable[[Dict[str, Any]], None]]):
    def _callback(event: Dict[str, Any]) -> None:
        for callback in callbacks:
            if callback is None:
                continue
            try:
                callback(event)
            except Exception:
                continue

    return _callback
