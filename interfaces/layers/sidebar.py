from __future__ import annotations

import json
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from chappie_core.system_probe import (
    format_cpu_load_line,
    format_gpu_line,
    format_memory_line,
)
from chappie_core.llm_status import format_llm_status
from interfaces.layers.base import InterfaceLayer
from interfaces.ui_theme import xbox_title, style, ANSI_GREEN, format_progress_bar


class SidebarLayer(InterfaceLayer):
    def __init__(self, refresh_seconds: float = 2.0) -> None:
        super().__init__(id="sidebar", priority=30, column="right")
        self.refresh_seconds = refresh_seconds
        self._last_refresh = 0.0
        self._cached_lines: List[str] = []
        self._frame_index = 0
        self._pipeline_step_averages: dict[str, float] = {}
        self._pipeline_step_averages_at = 0.0
        self._pipeline_step_averages_ttl = 30.0
        self._pipeline_root: Optional[Path] = None
        self._pipeline_root_at = 0.0
        self._pipeline_root_ttl = 30.0

    def render(self, ctx) -> str:
        now = time.time()
        if now - self._last_refresh < self.refresh_seconds and self._cached_lines:
            return "\n".join(self._cached_lines)

        pipeline_state = getattr(ctx, "pipeline_state", {}) or {}
        status = None
        external = False
        if pipeline_state.get("state") == "running":
            status = self._load_pipeline_status(pipeline_state.get("run_id"))
            if status and str(status.get("state") or "").lower() != "running":
                status = None
        if status is None and pipeline_state.get("state") != "running":
            status = self._find_running_pipeline_status()
            external = status is not None
        if status or pipeline_state.get("state") == "running":
            lines = self._render_pipeline_sidebar(
                ctx,
                status=status,
                pipeline_state=pipeline_state,
                external=external,
            )
        else:
            lines = self._render_idle_sidebar(ctx)

        self._cached_lines = lines
        self._last_refresh = now
        return "\n".join(lines)

    def _render_pipeline_sidebar(
        self,
        ctx,
        *,
        status: Optional[dict],
        pipeline_state: dict,
        external: bool,
    ) -> List[str]:
        lines: List[str] = [xbox_title("Pipeline")]
        payload = getattr(ctx, "status_payload", {}) or {}

        run_id = "-"
        step = "-"
        step_index = 0
        step_count = None
        step_status = None

        if status:
            run_id = status.get("run_id") or run_id
            step = status.get("current_step") or status.get("last_step") or step
            step_index = status.get("current_step_index") or status.get("last_step_index") or step_index
            steps_requested = status.get("steps_requested")
            if isinstance(steps_requested, list):
                step_count = len(steps_requested)
            step_status = status.get("current_step_status")
        else:
            run_id = pipeline_state.get("run_id") or run_id
            step = pipeline_state.get("step") or step
            step_index = pipeline_state.get("step_index") or step_index
            step_count = pipeline_state.get("step_count")

        try:
            step_index = int(step_index)
        except (TypeError, ValueError):
            step_index = 0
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
        lines.append(f"Run: {_trim_line(str(run_id), 38)}")
        if step_status:
            lines.append(f"Status: {_trim_line(str(step_status), 38)}")
        if external:
            lines.append("Source: external")
        if status:
            eta_parts = []
            step_eta = self._estimate_step_eta(status)
            run_eta = self._estimate_pipeline_eta(status)
            if step_eta is not None:
                eta_parts.append(self._format_eta(step_eta, "step"))
            if run_eta is not None:
                eta_parts.append(self._format_eta(run_eta, "run"))
            if eta_parts:
                lines.append(_trim_line(f"ETA: {' '.join(eta_parts)}", 38))
            count_lines = self._render_counts(status)
            if count_lines:
                lines.append("")
                lines.append(xbox_title("Counts"))
                lines.extend(count_lines)

        lines.append("")
        lines.append(xbox_title("Session"))
        lines.append(f"LLM: {format_llm_status(payload, getattr(ctx, 'language', 'en'))}")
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
        lines.append(f"LLM: {format_llm_status(payload, getattr(ctx, 'language', 'en'))}")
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

    def _pipeline_workspace_root(self) -> Path:
        now = time.time()
        if self._pipeline_root and now - self._pipeline_root_at < self._pipeline_root_ttl:
            return self._pipeline_root
        root = Path("storage") / "pipelines"
        try:
            from chappie_core.settings_store import SETTINGS_PATH, load_settings

            settings = load_settings(SETTINGS_PATH)
            raw = str(settings.get("pipeline_workspace_root") or "").strip()
            if raw:
                root = Path(raw)
        except Exception:
            pass
        self._pipeline_root = root
        self._pipeline_root_at = now
        return root

    def _load_pipeline_status(self, run_id: Optional[str]) -> Optional[dict]:
        if not run_id:
            return None
        status_path = self._pipeline_workspace_root() / str(run_id) / "pipeline_status.json"
        if not status_path.exists():
            return None
        try:
            return json.loads(status_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _find_running_pipeline_status(self) -> Optional[dict]:
        root = self._pipeline_workspace_root()
        if not root.exists():
            return None
        latest_payload = None
        latest_mtime = 0.0
        for status_path in root.glob("*/pipeline_status.json"):
            try:
                payload = json.loads(status_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if str(payload.get("state") or "").lower() != "running":
                continue
            try:
                mtime = status_path.stat().st_mtime
            except OSError:
                continue
            if mtime >= latest_mtime:
                latest_mtime = mtime
                latest_payload = payload
        return latest_payload

    def _load_pipeline_step_averages(self) -> dict[str, float]:
        now = time.time()
        if now - self._pipeline_step_averages_at < self._pipeline_step_averages_ttl:
            return dict(self._pipeline_step_averages)
        totals: dict[str, float] = {}
        counts: dict[str, int] = {}
        root = self._pipeline_workspace_root()
        for summary_path in root.glob("*/pipeline_summary.json"):
            try:
                payload = json.loads(summary_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            durations = payload.get("stats", {}).get("step_durations") or {}
            if not isinstance(durations, dict):
                continue
            for step, duration in durations.items():
                try:
                    value = float(duration)
                except (TypeError, ValueError):
                    continue
                if value <= 0:
                    continue
                totals[step] = totals.get(step, 0.0) + value
                counts[step] = counts.get(step, 0) + 1
        averages = {
            step: totals[step] / counts[step] for step in totals if counts.get(step, 0) > 0
        }
        self._pipeline_step_averages = dict(averages)
        self._pipeline_step_averages_at = now
        return averages

    @staticmethod
    def _parse_iso_timestamp(value: Optional[str]) -> Optional[float]:
        if not value:
            return None
        try:
            dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError):
            return None
        return dt.replace(tzinfo=timezone.utc).timestamp()

    def _estimate_pipeline_eta(self, status: dict) -> Optional[int]:
        steps_requested = status.get("steps_requested")
        if not isinstance(steps_requested, list) or not steps_requested:
            return None
        averages = self._load_pipeline_step_averages()
        if not averages:
            return None
        current_step = status.get("current_step") or status.get("last_step")
        current_index = status.get("current_step_index") or status.get("last_step_index")
        if current_index is None and current_step in steps_requested:
            current_index = steps_requested.index(current_step) + 1
        start_idx = max(0, int(current_index or 1) - 1)
        remaining = steps_requested[start_idx:]
        total = 0.0
        for step in remaining:
            duration = averages.get(step)
            if duration:
                total += duration
        started_at = status.get("current_step_started_at")
        if current_step and started_at and current_step in averages:
            started_ts = self._parse_iso_timestamp(started_at)
            if started_ts:
                elapsed = time.time() - started_ts
                if elapsed > 0:
                    total = max(0.0, total - elapsed)
        if total <= 0:
            return None
        return int(total)

    def _estimate_step_eta(self, status: dict) -> Optional[int]:
        current_step = status.get("current_step") or status.get("last_step")
        if not current_step:
            return None
        averages = self._load_pipeline_step_averages()
        duration = averages.get(current_step)
        if not duration:
            return None
        started_at = status.get("current_step_started_at")
        if not started_at:
            return int(duration)
        started_ts = self._parse_iso_timestamp(started_at)
        if not started_ts:
            return int(duration)
        elapsed = time.time() - started_ts
        remaining = max(0.0, duration - elapsed)
        return int(remaining)

    @staticmethod
    def _format_eta(seconds: Optional[int], label: str) -> str:
        if seconds is None:
            return f"{label}=?"
        if seconds < 60:
            return f"{label}~{seconds}s"
        minutes, sec = divmod(seconds, 60)
        if minutes < 60:
            return f"{label}~{minutes}m{sec:02d}s"
        hours, minutes = divmod(minutes, 60)
        return f"{label}~{hours}h{minutes:02d}m"

    def _render_counts(self, status: dict) -> List[str]:
        counts = status.get("counts")
        if not isinstance(counts, dict):
            return []
        lines: List[str] = []

        def add(label: str, key: str) -> None:
            value = counts.get(key)
            if value is None:
                return
            try:
                value = int(value)
            except (TypeError, ValueError):
                return
            lines.append(_trim_line(f"{label}: {value}", 38))

        add("Scan", "scan_files")
        add("Manifest", "manifest_files")
        add("Candidates", "build_records")
        add("Transcribed", "transcribed_records")
        add("Extracted", "extract_records")
        add("Teach units", "teach_records")
        add("Teach kept", "teach_quality_kept")
        add("Ready units", "training_ready_records")
        add("Quality kept", "quality_filtered_records")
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
