from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import List, Optional

from chappie_core.system_probe import (
    format_cpu_load_line,
    format_gpu_line,
    format_memory_line,
)
from interfaces.layers.base import InterfaceLayer
from interfaces.ui_theme import xbox_title, style, ANSI_GREEN, format_progress_bar


class SidebarLayer(InterfaceLayer):
    def __init__(self, refresh_seconds: float = 2.0) -> None:
        super().__init__(id="sidebar", priority=30, column="right")
        self.refresh_seconds = refresh_seconds
        self._last_refresh = 0.0
        self._cached_lines: List[str] = []
        self._frame_index = 0

    def render(self, ctx) -> str:
        now = time.time()
        if now - self._last_refresh < self.refresh_seconds and self._cached_lines:
            return "\n".join(self._cached_lines)

        pipeline_state = getattr(ctx, "pipeline_state", {}) or {}
        if pipeline_state.get("state") == "running":
            lines = self._render_pipeline_sidebar(ctx)
        else:
            lines = self._render_idle_sidebar(ctx)

        self._cached_lines = lines
        self._last_refresh = now
        return "\n".join(lines)

    def _render_pipeline_sidebar(self, ctx) -> List[str]:
        lines: List[str] = [xbox_title("Pipeline")]
        pipeline_state = getattr(ctx, "pipeline_state", {}) or {}
        payload = getattr(ctx, "status_payload", {}) or {}
        run_id = pipeline_state.get("run_id") or "-"
        step = pipeline_state.get("step") or "-"
        step_index = int(pipeline_state.get("step_index") or 0)
        step_count = pipeline_state.get("step_count")
        try:
            step_count = int(step_count) if step_count is not None else None
        except (TypeError, ValueError):
            step_count = None
        if step_count:
            lines.append(f"Step: {step} ({step_index}/{step_count})")
            lines.append(
                f"Progress: {format_progress_bar(current=step_index, total=step_count, width=24)}"
            )
        else:
            lines.append(f"Step: {step} ({step_index})")
        lines.append(f"Run: {run_id}")
        lines.append("")
        lines.append(xbox_title("Session"))
        lines.append(f"LLM: {payload.get('llm_provider') or '-'}/{payload.get('llm_device') or '-'}")
        lines.append(f"Preset: {payload.get('ui_preset') or '-'}")
        last_error = payload.get("last_error") or "-"
        if last_error and last_error != "-":
            lines.append(f"Last error: {_trim_line(str(last_error), 38)}")
        lines.append("")
        lines.append(xbox_title("System"))
        cpu_line = format_cpu_load_line()
        if cpu_line:
            lines.append(cpu_line)
        mem_line = format_memory_line()
        if mem_line:
            lines.append(mem_line)
        gpu_line = format_gpu_line()
        if gpu_line:
            lines.append(gpu_line)

        lines.append("")
        lines.append(xbox_title("Chappie Tasks"))
        running_tasks = list(getattr(ctx, "running_tasks", []) or [])
        if running_tasks:
            lines.append(f"Active: {len(running_tasks)}")
            lines.extend(_trim_lines(running_tasks, 38))
        else:
            lines.append("none")

        sync_line = _get_sync_status_line()
        if sync_line:
            lines.append(sync_line)

        lines.append("")
        lines.append(xbox_title("Processes"))
        lines.extend(_get_process_lines())

        status_messages = list(getattr(ctx, "status_messages", []) or [])
        if status_messages:
            lines.append("")
            lines.append(xbox_title("Chappie"))
            lines.extend(_trim_lines(status_messages, 38))
        return lines

    def _render_idle_sidebar(self, ctx) -> List[str]:
        lines: List[str] = [xbox_title("Chappie")]
        payload = getattr(ctx, "status_payload", {}) or {}
        lines.append("Mode: idle")
        lines.append("")
        lines.append(xbox_title("Session"))
        lines.append(f"LLM: {payload.get('llm_provider') or '-'}/{payload.get('llm_device') or '-'}")
        lines.append(f"Preset: {payload.get('ui_preset') or '-'}")
        lines.append("")
        lines.append(xbox_title("System"))
        cpu_line = format_cpu_load_line()
        if cpu_line:
            lines.append(cpu_line)
        mem_line = format_memory_line()
        if mem_line:
            lines.append(mem_line)
        gpu_line = format_gpu_line()
        if gpu_line:
            lines.append(gpu_line)
        sync_line = _get_sync_status_line()
        if sync_line:
            lines.append(sync_line)

        lines.append("")
        lines.append(xbox_title("Lava"))
        frame = _lava_frame(self._frame_index)
        self._frame_index = (self._frame_index + 1) % _lava_frame_count()
        lines.extend([style(line, color=ANSI_GREEN, dim=True) for line in frame])
        return lines


def _get_sync_status_line() -> Optional[str]:
    path = Path("storage") / "session_state.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    entry = payload.get("sync")
    if not isinstance(entry, dict):
        return None
    status = str(entry.get("status") or "pending")
    pending = bool(entry.get("pending", False))
    state = "pending" if pending else "done"
    return f"Sync: {status} ({state})"


def _get_process_lines(limit: int = 3) -> List[str]:
    ps = shutil.which("ps")
    if not ps:
        return ["ps not available"]
    try:
        result = subprocess.run(
            [ps, "-eo", "pid,comm,%cpu,%mem", "--sort=-%cpu"],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except Exception:
        return ["ps failed"]
    lines = (result.stdout or "").strip().splitlines()
    if len(lines) <= 1:
        return ["no process data"]
    top = lines[1 : 1 + limit]
    output = []
    for row in top:
        output.append(_trim_line(row, 38))
    return output


def _trim_lines(lines: List[str], limit: int) -> List[str]:
    return [_trim_line(line, limit) for line in lines]


def _lava_frame(index: int) -> List[str]:
    frames = [
        [
            "   .   o   .   ",
            "  ooo  ..  o  ",
            "   .. ooo  .  ",
            " o   .   o   ",
            "  . o  ..  . ",
            "    o   .    ",
        ],
        [
            "  o   .   o  ",
            "   .. ooo .. ",
            "  ooo  ..  o ",
            " .   o   .  ",
            "  o  ..  o  ",
            "   .   o    ",
        ],
        [
            "   o   .   o ",
            "  .. ooo  .. ",
            " ooo  ..  o ",
            "  .  o   . ",
            " .  .. o   ",
            "   o   .   ",
        ],
    ]
    return frames[index % len(frames)]


def _lava_frame_count() -> int:
    return 3


def _trim_line(text: str, limit: int) -> str:
    raw = str(text)
    if len(raw) <= limit:
        return raw
    return raw[: max(0, limit - 3)].rstrip() + "..."
