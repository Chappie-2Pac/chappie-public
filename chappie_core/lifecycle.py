from typing import Any, Dict, Optional
from datetime import datetime


class LifecycleManager:
    """
    Verwaltet den Lebenszyklus von Chappie.

    Keine Logik.
    Keine Entscheidungen.
    Nur strukturierte Übergänge und Hooks.
    """

    def __init__(self) -> None:
        self.started_at: Optional[datetime] = None
        self.last_execution_at: Optional[datetime] = None
        self.execution_count: int = 0

    # -------------------------
    # System lifecycle
    # -------------------------

    def on_initialize(self) -> None:
        self.started_at = datetime.utcnow()

    def on_shutdown(self) -> None:
        pass

    # -------------------------
    # Execution lifecycle
    # -------------------------

    def on_execute_start(self, instruction: str) -> None:
        self.last_execution_at = datetime.utcnow()
        self.execution_count += 1

    def on_execute_end(
        self,
        instruction: str,
        result: Dict[str, Any],
    ) -> None:
        pass

    # -------------------------
    # Introspection
    # -------------------------

    def status(self) -> Dict[str, Any]:
        return {
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "last_execution_at": (
                self.last_execution_at.isoformat()
                if self.last_execution_at
                else None
            ),
            "execution_count": self.execution_count,
        }
