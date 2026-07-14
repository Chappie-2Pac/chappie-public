from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from chappie_core.interface_events import (
    PIPELINE_COMPLETE,
    PIPELINE_ERROR,
    PIPELINE_START,
    PIPELINE_STEP_END,
    PIPELINE_STEP_SKIP,
    PIPELINE_STEP_START,
    STATUS_PAYLOAD,
    UI_CONTEXT,
)
from interfaces.layers.base import InterfaceLayer


@dataclass
class InterfaceContext:
    language: str = "en"
    status_context: str = "main"
    status_payload: Dict[str, Any] = field(default_factory=dict)
    pipeline_state: Dict[str, Any] = field(default_factory=dict)
    status_messages: List[str] = field(default_factory=list)
    running_tasks: List[str] = field(default_factory=list)
    last_event: Optional[Dict[str, Any]] = None


class InterfaceManager:
    def __init__(
        self,
        context: Optional[InterfaceContext] = None,
        *,
        auto_render: bool = False,
        sidebar_mode: str = "inline",
        sidebar_state_path: Optional[Path] = None,
        sidebar_write_interval: float = 1.0,
    ) -> None:
        self.context = context or InterfaceContext()
        self.auto_render = auto_render
        self._layers: List[InterfaceLayer] = []
        self.sidebar_mode = (sidebar_mode or "inline").strip().lower()
        self.sidebar_state_path = sidebar_state_path
        self.sidebar_write_interval = max(0.1, float(sidebar_write_interval or 1.0))
        self._last_sidebar_write = 0.0
        self._last_right_lines: List[str] = []

    def push(self, layer: InterfaceLayer) -> None:
        if any(existing.id == layer.id for existing in self._layers):
            return
        self._layers.append(layer)
        self._layers.sort(key=lambda item: item.priority)
        try:
            layer.on_enter(self.context)
        except Exception:
            pass

    def pop(self, layer_id: Optional[str] = None) -> None:
        if not self._layers:
            return
        if layer_id is None:
            layer = self._layers.pop()
            try:
                layer.on_exit(self.context)
            except Exception:
                pass
            return
        remaining: List[InterfaceLayer] = []
        for layer in self._layers:
            if layer.id == layer_id:
                try:
                    layer.on_exit(self.context)
                except Exception:
                    pass
            else:
                remaining.append(layer)
        self._layers = remaining

    def replace(self, layer: InterfaceLayer) -> None:
        self.pop(layer.id)
        self.push(layer)

    def set_status_context(self, context: str) -> None:
        self.context.status_context = context

    def update_status_payload(self, payload: Dict[str, Any]) -> None:
        self.context.status_payload = dict(payload)

    def update_tasks(self, tasks: List[str]) -> None:
        self.context.running_tasks = list(tasks)

    def push_status_message(self, message: str) -> None:
        self._push_status_message(message)

    def publish(self, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
        event_payload = dict(payload or {})
        event = {"type": event_type, "payload": event_payload}
        self.context.last_event = event
        self._update_context_for_event(event_type, event_payload)
        for layer in list(self._layers):
            try:
                layer.on_event(event, self.context)
            except Exception:
                continue
        if self.auto_render:
            self.render_to_stdout()

    def publish_event(self, payload: Dict[str, Any]) -> None:
        event_type = str(payload.get("event") or "event")
        self.publish(event_type, payload)

    def handle_input(self, text: str) -> bool:
        for layer in sorted(self._layers, key=lambda item: item.priority, reverse=True):
            try:
                if layer.handle_input(text, self.context):
                    return True
            except Exception:
                continue
        return False

    def render(self) -> str:
        left_lines, right_lines = self._collect_lines()
        self._last_right_lines = list(right_lines)
        if self.sidebar_mode == "sidecar":
            self._write_sidebar_state(right_lines)
            return "\n".join(left_lines)
        if self.sidebar_mode == "off":
            return "\n".join(left_lines)
        return self._render_columns(left_lines, right_lines)

    def render_to_stdout(self) -> None:
        output = self.render()
        if output:
            print(output)

    def _collect_lines(self) -> Tuple[List[str], List[str]]:
        left_lines: List[str] = []
        right_lines: List[str] = []
        for layer in sorted(self._layers, key=lambda item: item.priority):
            try:
                output = layer.render(self.context)
            except Exception:
                output = ""
            if not output:
                continue
            column = getattr(layer, "column", "left")
            if column == "right":
                right_lines.extend(output.splitlines())
            else:
                left_lines.extend(output.splitlines())
        return left_lines, right_lines

    def _write_sidebar_state(self, right_lines: List[str]) -> None:
        if not self.sidebar_state_path:
            return
        now = time.time()
        if now - self._last_sidebar_write < self.sidebar_write_interval:
            return
        payload = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "lines": list(right_lines),
            "line_count": len(right_lines),
        }
        path = Path(self.sidebar_state_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        tmp_path.replace(path)
        self._last_sidebar_write = now

    def _update_context_for_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        if event_type == UI_CONTEXT:
            context_value = str(payload.get("context") or "main")
            self.context.status_context = context_value
            return
        if event_type == STATUS_PAYLOAD:
            self.context.status_payload = dict(payload.get("payload") or payload)
            return
        if event_type == PIPELINE_START:
            self.context.pipeline_state = {
                "state": "running",
                "run_id": payload.get("run_id"),
                "step": None,
                "step_index": 0,
                "step_count": payload.get("step_count") or payload.get("steps_count"),
            }
            self._push_status_message(
                f"Pipeline start: {payload.get('run_id') or '-'}"
            )
            return
        if event_type in {PIPELINE_STEP_START, PIPELINE_STEP_END, PIPELINE_STEP_SKIP}:
            state = dict(self.context.pipeline_state or {})
            state["state"] = "running"
            state["step"] = payload.get("step")
            state["step_index"] = payload.get("step_index") or state.get("step_index", 0)
            if payload.get("step_count"):
                state["step_count"] = payload.get("step_count")
            self.context.pipeline_state = state
            step_label = payload.get("step") or "-"
            step_index = payload.get("step_index") or state.get("step_index", 0)
            self._push_status_message(f"{event_type}: {step_label} ({step_index})")
            return
        if event_type == PIPELINE_COMPLETE:
            state = dict(self.context.pipeline_state or {})
            state["state"] = "completed"
            self.context.pipeline_state = state
            self._push_status_message("Pipeline complete.")
            return
        if event_type == PIPELINE_ERROR:
            state = dict(self.context.pipeline_state or {})
            state["state"] = "error"
            state["error"] = payload.get("error")
            self.context.pipeline_state = state
            error_text = str(payload.get("error") or "unknown error")
            if len(error_text) > 80:
                error_text = error_text[:77].rstrip() + "..."
            self._push_status_message(f"Pipeline error: {error_text}")

    def _render_columns(self, left_lines: List[str], right_lines: List[str]) -> str:
        if not right_lines:
            return "\n".join(left_lines)
        width = shutil.get_terminal_size(fallback=(120, 24)).columns
        sidebar_width = min(40, max(24, width // 3))
        left_width = width - sidebar_width - 2
        if left_width < 20:
            merged = left_lines[:]
            merged.append("")
            merged.extend(right_lines)
            return "\n".join(merged)
        max_lines = max(len(left_lines), len(right_lines))
        left_pad = left_lines + [""] * (max_lines - len(left_lines))
        right_pad = right_lines + [""] * (max_lines - len(right_lines))
        merged: List[str] = []
        for left, right in zip(left_pad, right_pad):
            left_text = left[:left_width]
            right_text = right[:sidebar_width]
            merged.append(f"{left_text:<{left_width}}  {right_text}")
        return "\n".join(merged)

    def _push_status_message(self, message: str) -> None:
        messages = list(self.context.status_messages or [])
        messages.append(str(message))
        if len(messages) > 6:
            messages = messages[-6:]
        self.context.status_messages = messages
