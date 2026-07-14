from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from chappie_core.lock_registry import LockRegistry, LockTimeout


def test_lock_registry_acquire_release(tmp_path: Path) -> None:
    registry = LockRegistry(tmp_path)
    handle = registry.acquire("gpu", timeout_seconds=0)
    with pytest.raises(LockTimeout):
        registry.acquire("gpu", timeout_seconds=0)
    registry.release(handle)
    handle2 = registry.acquire("gpu", timeout_seconds=0)
    registry.release(handle2)


def test_lock_registry_stale_lock(tmp_path: Path) -> None:
    registry = LockRegistry(tmp_path)
    path = registry._lock_path("stale")
    payload = {"timestamp": time.time() - 10_000}
    path.write_text(json.dumps(payload), encoding="utf-8")
    handle = registry.acquire("stale", timeout_seconds=0, stale_seconds=1)
    registry.release(handle)


def test_lock_registry_stale_pid(tmp_path: Path) -> None:
    registry = LockRegistry(tmp_path)
    path = registry._lock_path("stale_pid")
    payload = {"pid": 999_999, "timestamp": time.time()}
    path.write_text(json.dumps(payload), encoding="utf-8")
    handle = registry.acquire("stale_pid", timeout_seconds=0, stale_seconds=3600)
    registry.release(handle)


def test_lock_registry_stale_mtime(tmp_path: Path) -> None:
    registry = LockRegistry(tmp_path)
    path = registry._lock_path("stale_mtime")
    path.write_text("{}", encoding="utf-8")
    old = time.time() - 10_000
    os.utime(path, (old, old))
    handle = registry.acquire("stale_mtime", timeout_seconds=0, stale_seconds=1)
    registry.release(handle)
