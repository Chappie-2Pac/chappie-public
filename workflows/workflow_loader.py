from __future__ import annotations

import importlib
from typing import Dict, Type, Optional

from workflows.workflow_base import WorkflowBase


class WorkflowLoader:
    """
    Central registry and loader for Chappie workflows.

    Supports:
    - explicit registration
    - lazy loading via import paths
    """

    def __init__(self) -> None:
        self._registry: Dict[str, Type[WorkflowBase]] = {}

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(self, name: str, workflow_cls: Type[WorkflowBase]) -> None:
        if not issubclass(workflow_cls, WorkflowBase):
            raise TypeError("workflow_cls must inherit from WorkflowBase")

        self._registry[name] = workflow_cls

    def register_from_path(self, name: str, import_path: str) -> None:
        """
        Register a workflow using a dotted import path.

        Example:
            workflows.examples.chat.ChatWorkflow
        """
        module_path, class_name = import_path.rsplit(".", 1)
        module = importlib.import_module(module_path)
        workflow_cls = getattr(module, class_name)

        self.register(name, workflow_cls)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def create(
        self,
        name: str,
        *,
        instance_name: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> WorkflowBase:
        if name not in self._registry:
            raise KeyError(f"Workflow '{name}' is not registered")

        workflow_cls = self._registry[name]
        return workflow_cls(
            name=instance_name or name,
            metadata=metadata,
        )

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def available_workflows(self) -> Dict[str, str]:
        """
        Returns a mapping of workflow name to class path.
        """
        result = {}
        for name, cls in self._registry.items():
            result[name] = f"{cls.__module__}.{cls.__name__}"
        return result
