import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


class LifecycleManager:
    """
    Verwaltet den Lebenszyklus von Chappie.

    Keine Logik.
    Keine Entscheidungen.
    Nur strukturierte Übergänge und Hooks.
    """

    def __init__(
        self,
        *,
        state_path: Optional[Path] = None,
        persist: bool = True,
        load_state: bool = True,
    ) -> None:
        self.started_at: Optional[datetime] = None
        self.last_execution_at: Optional[datetime] = None
        self.execution_count: int = 0
        self.last_execution_status: Optional[str] = None
        self._persist = persist
        self._state_path = state_path or (Path("storage") / "lifecycle_state.json")
        if self._persist and load_state:
            self._load_state()

    # -------------------------
    # System lifecycle
    # -------------------------

    def on_initialize(self) -> None:
        self.started_at = datetime.now(timezone.utc).replace(tzinfo=None)
        self._save_state()

    def on_shutdown(self) -> None:
        self._save_state()

    # -------------------------
    # Execution lifecycle
    # -------------------------

    def on_execute_start(self, instruction: str) -> None:
        self.last_execution_at = datetime.now(timezone.utc).replace(tzinfo=None)
        self.execution_count += 1
        self._save_state()

    def on_execute_end(
        self,
        instruction: str,
        result: Dict[str, Any],
    ) -> None:
        if isinstance(result, dict):
            status = result.get("status")
            if status:
                self.last_execution_status = str(status)
        self._save_state()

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
            "last_execution_status": self.last_execution_status,
        }

    def _load_state(self) -> None:
        if not self._state_path.exists():
            return
        try:
            payload = json.loads(self._state_path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        self.started_at = _parse_datetime(payload.get("started_at"))
        self.last_execution_at = _parse_datetime(payload.get("last_execution_at"))
        count = payload.get("execution_count")
        if isinstance(count, int) and count >= 0:
            self.execution_count = count
        status = payload.get("last_execution_status")
        if status:
            self.last_execution_status = str(status)

    def _save_state(self) -> None:
        if not self._persist:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "started_at": _format_datetime(self.started_at),
            "last_execution_at": _format_datetime(self.last_execution_at),
            "execution_count": self.execution_count,
            "last_execution_status": self.last_execution_status,
        }
        self._state_path.write_text(
            json.dumps(payload, ensure_ascii=True, indent=2),
            encoding="utf-8",
        )


def _format_datetime(value: Optional[datetime]) -> Optional[str]:
    if not value:
        return None
    return value.isoformat()


def _parse_datetime(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except Exception:
        return None
