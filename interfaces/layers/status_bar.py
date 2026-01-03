from __future__ import annotations

from interfaces.help_content import render_status_bar
from interfaces.layers.base import InterfaceLayer


class StatusBarLayer(InterfaceLayer):
    def __init__(self) -> None:
        super().__init__(id="status_bar", priority=10)

    def render(self, ctx) -> str:
        context = getattr(ctx, "status_context", "main")
        language = getattr(ctx, "language", "en")
        payload = getattr(ctx, "status_payload", {}) or {}
        return render_status_bar(context, language, payload)
