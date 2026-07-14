from __future__ import annotations

from interfaces.layers.base import InterfaceLayer
from interfaces.ui_theme import format_progress_bar, xbox_title


class PipelineProgressLayer(InterfaceLayer):
    def __init__(self) -> None:
        super().__init__(id="pipeline_progress", priority=20)

    def render(self, ctx) -> str:
        state = getattr(ctx, "pipeline_state", {}) or {}
        if not state:
            return ""
        status = state.get("state")
        if status not in {"running", "completed", "error"}:
            return ""

        run_id = state.get("run_id")
        step = state.get("step") or "-"
        step_index = int(state.get("step_index") or 0)
        step_count = state.get("step_count")
        try:
            step_count = int(step_count) if step_count is not None else None
        except (TypeError, ValueError):
            step_count = None

        bar = format_progress_bar(current=step_index, total=step_count)
        title = xbox_title("Pipeline")
        suffix = f"{step_index}/{step_count}" if step_count else str(step_index)
        line = f"{title} {suffix} | step={step} {bar}"
        if run_id:
            line = f"{line} | run={run_id}"
        if status == "error":
            error = state.get("error") or "unknown error"
            line = f"{line} | error={error}"
        return line
