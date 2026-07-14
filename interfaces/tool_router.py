from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[[Dict[str, Any]], Any]
    returns: Optional[str] = None

    def schema(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "returns": self.returns or "JSON-serializable result",
        }


class ToolRouter:
    """
    Registry + dispatcher for LLM-callable tools.

    Tools must be read-only and deterministic.
    """

    def __init__(self) -> None:
        self._tools: Dict[str, ToolSpec] = {}

    def register(self, tool: ToolSpec) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def list_tools(self) -> List[str]:
        return sorted(self._tools.keys())

    def schemas(self) -> List[Dict[str, Any]]:
        return [self._tools[name].schema() for name in self.list_tools()]

    def call(self, name: str, args: Optional[Dict[str, Any]] = None) -> Any:
        if name not in self._tools:
            raise KeyError(f"Unknown tool: {name}")
        payload = args or {}
        if not isinstance(payload, dict):
            raise TypeError("Tool args must be a JSON object.")
        return self._tools[name].handler(payload)
