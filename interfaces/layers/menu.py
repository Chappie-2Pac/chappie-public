from __future__ import annotations

from interfaces.layers.base import InterfaceLayer


class MenuLayer(InterfaceLayer):
    def __init__(self) -> None:
        super().__init__(id="menu", priority=5)
        self._menu_text = ""

    def set_menu(self, text: str) -> None:
        self._menu_text = text or ""

    def render(self, ctx) -> str:
        return self._menu_text
