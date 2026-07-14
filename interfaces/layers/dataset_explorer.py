from __future__ import annotations

import time
from pathlib import Path
from typing import List, Optional, Sequence

from chappie_core.dataset_explorer import render_text, resolve_workspaces, summarize_workspaces
from interfaces.layers.base import InterfaceLayer
from interfaces.ui_theme import xbox_title


class DatasetExplorerLayer(InterfaceLayer):
    def __init__(
        self,
        *,
        run_ids: Optional[Sequence[str]] = None,
        workspaces: Optional[Sequence[str]] = None,
        latest: int = 0,
        pipeline_root: Optional[Path] = None,
        refresh_seconds: float = 5.0,
    ) -> None:
        super().__init__(id="dataset_explorer", priority=20, column="left")
        self.run_ids = [str(item) for item in (run_ids or []) if str(item).strip()]
        self.workspaces = [str(item) for item in (workspaces or []) if str(item).strip()]
        self.latest = int(latest or 0)
        self.pipeline_root = pipeline_root
        self.refresh_seconds = max(0.5, float(refresh_seconds or 5.0))
        self._last_refresh = 0.0
        self._cached_lines: List[str] = []

    def render(self, ctx) -> str:
        now = time.time()
        if now - self._last_refresh < self.refresh_seconds and self._cached_lines:
            return "\n".join(self._cached_lines)

        lines: List[str] = [xbox_title("Dataset Explorer")]
        workspaces = resolve_workspaces(
            run_ids=self.run_ids,
            workspaces=self.workspaces,
            latest=self.latest,
            root=self.pipeline_root,
        )
        if not workspaces:
            lines.append("No runs found.")
            lines.append("Use --dataset-explorer-run-id, --dataset-explorer-workspace, or --dataset-explorer-latest.")
        else:
            summaries = summarize_workspaces(workspaces)
            for idx, summary in enumerate(summaries, start=1):
                rendered = render_text(summary).splitlines()
                if rendered and rendered[0].strip() == "== Dataset Explorer ==":
                    rendered = rendered[1:]
                if idx > 1:
                    lines.append("")
                lines.extend(rendered)

        self._cached_lines = lines
        self._last_refresh = now
        return "\n".join(lines)
