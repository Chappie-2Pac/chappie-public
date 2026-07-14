import json
from pathlib import Path

from chappie_core.lifecycle import LifecycleManager


def test_lifecycle_persists_state(tmp_path):
    state_path = tmp_path / "lifecycle_state.json"
    manager = LifecycleManager(state_path=state_path)
    manager.on_initialize()
    assert state_path.exists()

    manager.on_execute_start("test")
    manager.on_execute_end("test", {"status": "accepted"})

    payload = json.loads(state_path.read_text(encoding="utf-8"))
    assert payload["started_at"]
    assert payload["last_execution_at"]
    assert payload["execution_count"] == 1
    assert payload["last_execution_status"] == "accepted"

    reloaded = LifecycleManager(state_path=state_path)
    status = reloaded.status()
    assert status["execution_count"] == 1
    assert status["last_execution_status"] == "accepted"
