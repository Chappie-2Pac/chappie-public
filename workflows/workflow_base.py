from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Dict, Optional


class WorkflowState(str, Enum):
    """Lifecycle states of a workflow."""

    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WorkflowBase(ABC):
    """
    Abstract base class for all Chappie workflows.

    A workflow represents a structured, multi-step process that may involve:
    - reasoning
    - memory interaction
    - artifact creation
    - external interfaces

    This class is intentionally lightweight and framework-agnostic.
    """

    def __init__(self, name: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        self.name: str = name
        self.metadata: Dict[str, Any] = metadata or {}

        self.state: WorkflowState = WorkflowState.CREATED
        self.context: Dict[str, Any] = {}

    # ---------------------------------------------------------------------
    # Lifecycle control
    # ---------------------------------------------------------------------

    def start(self) -> None:
        if self.state != WorkflowState.CREATED:
            raise RuntimeError(f"Cannot start workflow in state: {self.state}")

        self.state = WorkflowState.RUNNING
        self.on_start()

    def pause(self) -> None:
        if self.state != WorkflowState.RUNNING:
            raise RuntimeError(f"Cannot pause workflow in state: {self.state}")

        self.state = WorkflowState.PAUSED
        self.on_pause()

    def resume(self) -> None:
        if self.state != WorkflowState.PAUSED:
            raise RuntimeError(f"Cannot resume workflow in state: {self.state}")

        self.state = WorkflowState.RUNNING
        self.on_resume()

    def cancel(self) -> None:
        if self.state in {WorkflowState.COMPLETED, WorkflowState.CANCELLED}:
            return

        self.state = WorkflowState.CANCELLED
        self.on_cancel()

    def fail(self, reason: Optional[str] = None) -> None:
        self.state = WorkflowState.FAILED
        if reason:
            self.context["failure_reason"] = reason
        self.on_fail(reason)

    def complete(self) -> None:
        if self.state != WorkflowState.RUNNING:
            raise RuntimeError(f"Cannot complete workflow in state: {self.state}")

        self.state = WorkflowState.COMPLETED
        self.on_complete()

    # ---------------------------------------------------------------------
    # Execution
    # ---------------------------------------------------------------------

    @abstractmethod
    def step(self) -> None:
        """
        Execute a single logical step of the workflow.

        Implementations may:
        - mutate self.context
        - read/write memory
        - create artifacts
        """
        raise NotImplementedError

    # ---------------------------------------------------------------------
    # Hooks (optional override points)
    # ---------------------------------------------------------------------

    def on_start(self) -> None:
        pass

    def on_pause(self) -> None:
        pass

    def on_resume(self) -> None:
        pass

    def on_cancel(self) -> None:
        pass

    def on_fail(self, reason: Optional[str]) -> None:
        pass

    def on_complete(self) -> None:
        pass

    # ---------------------------------------------------------------------
    # Introspection
    # ---------------------------------------------------------------------

    def status(self) -> Dict[str, Any]:
        """Return a structured snapshot of the workflow state."""
        return {
            "name": self.name,
            "state": self.state,
            "metadata": self.metadata,
            "context_keys": list(self.context.keys()),
        }
