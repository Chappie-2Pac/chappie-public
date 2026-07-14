from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class InterfaceLayer:
    id: str
    priority: int = 0
    column: str = "left"

    def on_enter(self, ctx: Any) -> None:
        return None

    def on_exit(self, ctx: Any) -> None:
        return None

    def on_event(self, event: Dict[str, Any], ctx: Any) -> None:
        return None

    def render(self, ctx: Any) -> str:
        return ""

    def handle_input(self, text: str, ctx: Any) -> bool:
        return False
