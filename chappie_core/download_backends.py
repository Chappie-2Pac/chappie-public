from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional
import os
import shutil
import subprocess
import time


SUPPORTED_BACKENDS = ("aria2c", "transmission")


def available_backends() -> Dict[str, bool]:
    return {
        "aria2c": bool(shutil.which("aria2c")),
        "transmission": bool(shutil.which("transmission-remote")),
    }


def resolve_backend(preferred: str) -> str:
    choice = (preferred or "").strip().lower()
    available = available_backends()
    if choice in SUPPORTED_BACKENDS and available.get(choice, False):
        return choice
    if choice not in {"", "auto"} and choice in SUPPORTED_BACKENDS:
        return ""
    for name in SUPPORTED_BACKENDS:
        if available.get(name, False):
            return name
    return ""


def enqueue_magnet(
    magnet: str,
    dest_dir: Path,
    *,
    backend: str,
    wait: bool = True,
    max_bytes: Optional[int] = None,
    seed_enabled: bool = False,
    seed_ratio: Optional[float] = None,
    seed_time_min: Optional[int] = None,
    upload_kbps: Optional[int] = None,
    transmission_host: Optional[str] = None,
    transmission_port: Optional[int] = None,
    transmission_user: Optional[str] = None,
    transmission_pass: Optional[str] = None,
) -> Dict[str, object]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    chosen = resolve_backend(backend)
    if not chosen:
        return {
            "source": magnet,
            "status": "skipped",
            "reason": "download_backend_unavailable",
            "backend": backend,
        }
    if chosen == "aria2c":
        return _enqueue_aria2c(
            magnet,
            dest_dir,
            wait=wait,
            max_bytes=max_bytes,
            seed_enabled=seed_enabled,
            seed_ratio=seed_ratio,
            seed_time_min=seed_time_min,
            upload_kbps=upload_kbps,
        )
    if chosen == "transmission":
        return _enqueue_transmission(
            magnet,
            dest_dir,
            host=transmission_host,
            port=transmission_port,
            user=transmission_user,
            password=transmission_pass,
            seed_enabled=seed_enabled,
            seed_ratio=seed_ratio,
            seed_time_min=seed_time_min,
            upload_kbps=upload_kbps,
        )
    return {
        "source": magnet,
        "status": "skipped",
        "reason": "download_backend_unknown",
        "backend": chosen,
    }


def _enqueue_aria2c(
    magnet: str,
    dest_dir: Path,
    *,
    wait: bool,
    max_bytes: Optional[int],
    seed_enabled: bool,
    seed_ratio: Optional[float],
    seed_time_min: Optional[int],
    upload_kbps: Optional[int],
) -> Dict[str, object]:
    cmd = [
        "aria2c",
        "--dir",
        str(dest_dir),
        "--continue=true",
        "--summary-interval=0",
        "--console-log-level=warn",
        "--download-result=hide",
        magnet,
    ]
    if seed_enabled:
        if seed_ratio is not None:
            cmd.insert(1, f"--seed-ratio={seed_ratio}")
        if seed_time_min is not None:
            cmd.insert(1, f"--seed-time={seed_time_min}")
    else:
        cmd.insert(1, "--seed-time=0")
    max_bytes_hint = max_bytes if (max_bytes and max_bytes > 0) else None
    if upload_kbps and upload_kbps > 0:
        cmd.insert(1, f"--max-upload-limit={upload_kbps}K")
    started = time.time()
    if not wait:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        payload = {
            "source": magnet,
            "status": "queued",
            "backend": "aria2c",
            "pid": process.pid,
        }
        if seed_enabled:
            payload["seed_enabled"] = True
        if seed_ratio is not None:
            payload["seed_ratio"] = seed_ratio
        if seed_time_min is not None:
            payload["seed_time_min"] = seed_time_min
        if upload_kbps:
            payload["upload_kbps"] = upload_kbps
        if max_bytes_hint:
            payload["max_bytes_hint"] = max_bytes_hint
        return payload
    try:
        result = subprocess.run(cmd, check=False, capture_output=True, text=True)
    except Exception as exc:
        return {
            "source": magnet,
            "status": "error",
            "backend": "aria2c",
            "error": str(exc),
        }
    payload: Dict[str, object] = {
        "source": magnet,
        "backend": "aria2c",
        "duration_sec": round(time.time() - started, 2),
    }
    if seed_enabled:
        payload["seed_enabled"] = True
    if seed_ratio is not None:
        payload["seed_ratio"] = seed_ratio
    if seed_time_min is not None:
        payload["seed_time_min"] = seed_time_min
    if upload_kbps:
        payload["upload_kbps"] = upload_kbps
    if max_bytes_hint:
        payload["max_bytes_hint"] = max_bytes_hint
    if result.returncode == 0:
        payload["status"] = "downloaded"
        return payload
    payload["status"] = "error"
    stderr = (result.stderr or "").strip()
    stdout = (result.stdout or "").strip()
    payload["error"] = stderr or stdout or f"exit_code_{result.returncode}"
    return payload


def _enqueue_transmission(
    magnet: str,
    dest_dir: Path,
    *,
    host: Optional[str],
    port: Optional[int],
    user: Optional[str],
    password: Optional[str],
    seed_enabled: bool,
    seed_ratio: Optional[float],
    seed_time_min: Optional[int],
    upload_kbps: Optional[int],
) -> Dict[str, object]:
    host_value = host or os.environ.get("CHAPPIE_TRANSMISSION_HOST", "127.0.0.1")
    port_value = port or os.environ.get("CHAPPIE_TRANSMISSION_PORT", "9091")
    user_value = user or os.environ.get("CHAPPIE_TRANSMISSION_USER", "")
    password_value = password or os.environ.get("CHAPPIE_TRANSMISSION_PASS", "")
    auth = f"{user_value}:{password_value}" if user_value or password_value else ""
    cmd = ["transmission-remote", f"{host_value}:{port_value}", "-a", magnet, "-w", str(dest_dir)]
    if auth:
        cmd.extend(["-n", auth])
    try:
        result = subprocess.run(cmd, check=False, capture_output=True, text=True)
    except Exception as exc:
        return {
            "source": magnet,
            "status": "error",
            "backend": "transmission",
            "error": str(exc),
        }
    if result.returncode == 0:
        payload = {
            "source": magnet,
            "status": "queued",
            "backend": "transmission",
            "host": host_value,
            "port": str(port_value),
        }
        if seed_enabled:
            payload["seed_enabled"] = True
        if seed_ratio is not None:
            payload["seed_ratio"] = seed_ratio
        if seed_time_min is not None:
            payload["seed_time_min"] = seed_time_min
        if upload_kbps:
            payload["upload_kbps"] = upload_kbps
        if seed_enabled or upload_kbps:
            payload["seed_control"] = "external"
        return payload
    stderr = (result.stderr or "").strip()
    stdout = (result.stdout or "").strip()
    return {
        "source": magnet,
        "status": "error",
        "backend": "transmission",
        "error": stderr or stdout or f"exit_code_{result.returncode}",
    }
