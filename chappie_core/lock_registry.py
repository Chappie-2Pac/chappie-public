from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class LockHandle:
    name: str
    path: Path
    token: str


class LockTimeout(RuntimeError):
    pass


class LockRegistry:
    def __init__(self, lock_dir: Path) -> None:
        self.lock_dir = lock_dir
        self.lock_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _safe_name(name: str) -> str:
        safe = []
        for char in name:
            if char.isalnum() or char in {"-", "_", "."}:
                safe.append(char)
            else:
                safe.append("_")
        cleaned = "".join(safe).strip("_.")
        return cleaned or "lock"

    def _lock_path(self, name: str) -> Path:
        safe = self._safe_name(name)
        return self.lock_dir / f"{safe}.lock"

    def _read_payload(self, path: Path) -> Dict[str, Any]:
        try:
            raw = path.read_text(encoding="utf-8")
            payload = json.loads(raw)
        except Exception:
            return {}
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _pid_alive(pid: int) -> Optional[bool]:
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return None
        return True

    def _is_stale(self, path: Path, *, stale_seconds: int) -> bool:
        if stale_seconds <= 0:
            return False
        payload = self._read_payload(path)
        pid = payload.get("pid")
        if isinstance(pid, int):
            alive = self._pid_alive(pid)
            if alive is False:
                return True
        stamp = payload.get("timestamp")
        if not isinstance(stamp, (int, float)):
            try:
                mtime = path.stat().st_mtime
            except OSError:
                return False
            return (time.time() - mtime) > stale_seconds
        return (time.time() - float(stamp)) > stale_seconds

    def acquire(
        self,
        name: str,
        *,
        timeout_seconds: Optional[int] = 0,
        poll_seconds: float = 1.0,
        stale_seconds: int = 3600,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> LockHandle:
        path = self._lock_path(name)
        token = uuid.uuid4().hex
        payload = {
            "token": token,
            "name": name,
            "pid": os.getpid(),
            "timestamp": time.time(),
            "metadata": metadata or {},
        }
        deadline = None
        if timeout_seconds is not None and timeout_seconds > 0:
            deadline = time.time() + timeout_seconds

        while True:
            try:
                fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if self._is_stale(path, stale_seconds=stale_seconds):
                    try:
                        path.unlink()
                        continue
                    except Exception:
                        pass
                if timeout_seconds == 0:
                    raise LockTimeout(f"Lock is already held: {name}")
                if deadline is not None and time.time() >= deadline:
                    raise LockTimeout(f"Timed out waiting for lock: {name}")
                time.sleep(max(0.1, poll_seconds))
                continue
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(json.dumps(payload, ensure_ascii=True, indent=2))
            except Exception:
                try:
                    path.unlink()
                except Exception:
                    pass
                raise
            return LockHandle(name=name, path=path, token=token)

    def release(self, handle: LockHandle) -> None:
        if not handle.path.exists():
            return
        payload = self._read_payload(handle.path)
        if payload.get("token") and payload.get("token") != handle.token:
            return
        try:
            handle.path.unlink()
        except Exception:
            return
