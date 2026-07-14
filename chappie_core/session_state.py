from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


SESSION_STATE_PATH = Path("storage") / "session_state.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_session_state(path: Path = SESSION_STATE_PATH) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    return payload


def save_session_state(state: Dict[str, Any], path: Path = SESSION_STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=True, indent=2), encoding="utf-8")


def set_resume_entry(entry: Dict[str, Any], path: Path = SESSION_STATE_PATH) -> Dict[str, Any]:
    state = load_session_state(path)
    entry = dict(entry)
    entry.setdefault("updated_at", _now_iso())
    state["resume"] = entry
    save_session_state(state, path)
    return state


def update_resume_status(
    *,
    pending: bool,
    status: Optional[str] = None,
    path: Path = SESSION_STATE_PATH,
) -> Dict[str, Any]:
    state = load_session_state(path)
    entry = dict(state.get("resume") or {})
    if not entry:
        return state
    entry["pending"] = bool(pending)
    if status:
        entry["status"] = status
    entry["updated_at"] = _now_iso()
    state["resume"] = entry
    save_session_state(state, path)
    return state


def update_resume_progress(
    *,
    run_id: str,
    step: Optional[str] = None,
    index: Optional[int] = None,
    status: Optional[str] = None,
    path: Path = SESSION_STATE_PATH,
) -> Dict[str, Any]:
    state = load_session_state(path)
    entry = dict(state.get("resume") or {})
    if not entry or entry.get("run_id") != run_id:
        return state
    progress = dict(entry.get("progress") or {})
    if step:
        entry["last_step"] = step
        progress["last_step"] = step
    if index is not None:
        entry["last_step_index"] = index
        progress["last_step_index"] = index
    if status:
        progress["last_status"] = status
    steps_done = list(progress.get("steps_done") or [])
    if step and status in {"completed", "skipped"} and step not in steps_done:
        steps_done.append(step)
    if steps_done:
        progress["steps_done"] = steps_done
    progress["updated_at"] = _now_iso()
    entry["progress"] = progress
    entry["updated_at"] = _now_iso()
    state["resume"] = entry
    save_session_state(state, path)
    return state


def get_resume_entry(path: Path = SESSION_STATE_PATH) -> Optional[Dict[str, Any]]:
    state = load_session_state(path)
    entry = state.get("resume")
    if not isinstance(entry, dict):
        return None
    return entry


def set_sync_entry(entry: Dict[str, Any], path: Path = SESSION_STATE_PATH) -> Dict[str, Any]:
    state = load_session_state(path)
    entry = dict(entry)
    entry.setdefault("updated_at", _now_iso())
    state["sync"] = entry
    save_session_state(state, path)
    return state


def update_sync_status(
    *,
    pending: bool,
    status: Optional[str] = None,
    path: Path = SESSION_STATE_PATH,
) -> Dict[str, Any]:
    state = load_session_state(path)
    entry = dict(state.get("sync") or {})
    if not entry:
        return state
    entry["pending"] = bool(pending)
    if status:
        entry["status"] = status
    entry["updated_at"] = _now_iso()
    state["sync"] = entry
    save_session_state(state, path)
    return state


def get_sync_entry(path: Path = SESSION_STATE_PATH) -> Optional[Dict[str, Any]]:
    state = load_session_state(path)
    entry = state.get("sync")
    if not isinstance(entry, dict):
        return None
    return entry


def record_shutdown(
    *,
    reason: str,
    status: str = "ok",
    path: Path = SESSION_STATE_PATH,
) -> Dict[str, Any]:
    state = load_session_state(path)
    state["last_shutdown"] = {
        "timestamp": _now_iso(),
        "reason": reason,
        "status": status,
    }
    save_session_state(state, path)
    return state


def build_resume_command(entry: Optional[Dict[str, Any]]) -> Optional[str]:
    if not entry:
        return None
    args = entry.get("args")
    if not isinstance(args, list) or not args:
        return None
    parts = ["python", "scripts/run_chappie.py"]
    parts.extend([str(item) for item in args])
    return " ".join(parts)
