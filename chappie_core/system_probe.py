from __future__ import annotations

import os
import shutil
import subprocess
from typing import Dict, Optional, Tuple


def cpu_load() -> Optional[Tuple[float, float, float]]:
    try:
        return os.getloadavg()
    except Exception:
        return None


def memory_kb() -> Optional[Tuple[int, int]]:
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            raw = handle.read().splitlines()
    except Exception:
        return None
    total_kb = None
    avail_kb = None
    for line in raw:
        if line.startswith("MemTotal:"):
            total_kb = _parse_meminfo_value(line)
        elif line.startswith("MemAvailable:"):
            avail_kb = _parse_meminfo_value(line)
    if total_kb is None or avail_kb is None:
        return None
    return total_kb, avail_kb


def format_cpu_load_line() -> Optional[str]:
    load = cpu_load()
    if not load:
        return None
    one, five, fifteen = load
    return f"CPU load: {one:.2f} {five:.2f} {fifteen:.2f}"


def format_memory_line() -> Optional[str]:
    meminfo = memory_kb()
    if not meminfo:
        return None
    total_kb, avail_kb = meminfo
    used_kb = max(0, total_kb - avail_kb)
    total_gb = total_kb / (1024 * 1024)
    used_gb = used_kb / (1024 * 1024)
    return f"RAM: {used_gb:.1f}/{total_gb:.1f} GB"


def gpu_stats() -> Optional[Dict[str, float]]:
    output = _run_nvidia_smi(
        ["--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"]
    )
    if not output:
        return None
    first = output.splitlines()[0].strip()
    parts = [item.strip() for item in first.split(",")]
    if len(parts) < 3:
        return None
    try:
        util = float(parts[0])
        used = float(parts[1])
        total = float(parts[2])
    except ValueError:
        return None
    return {"utilization": util, "memory_used_mb": used, "memory_total_mb": total}


def format_gpu_line() -> Optional[str]:
    stats = gpu_stats()
    if not stats:
        return None
    util = int(round(stats["utilization"]))
    used = int(round(stats["memory_used_mb"]))
    total = int(round(stats["memory_total_mb"]))
    return f"GPU: {util}% {used}/{total} MB"


def is_gpu_busy(threshold: int) -> bool:
    if threshold <= 0:
        return False
    stats = gpu_stats()
    if not stats:
        return False
    return stats["utilization"] >= float(threshold)


def detect_gpu(*, use_torch: bool = True) -> Dict[str, Optional[object]]:
    info: Dict[str, Optional[object]] = {"cuda_available": False, "device_name": None, "memory_gb": None}
    if use_torch:
        try:
            import torch

            info["cuda_available"] = bool(torch.cuda.is_available())
            if info["cuda_available"]:
                info["device_name"] = torch.cuda.get_device_name(0)
        except Exception:
            pass

    output = _run_nvidia_smi(["--query-gpu=memory.total", "--format=csv,noheader,nounits"])
    if output:
        line = output.splitlines()[0].strip()
        try:
            memory_mb = float(line)
        except ValueError:
            memory_mb = None
        if memory_mb is not None:
            info["memory_gb"] = round(memory_mb / 1024.0, 2)
            info["cuda_available"] = True
    return info


def _run_nvidia_smi(args: list[str]) -> Optional[str]:
    if not shutil.which("nvidia-smi"):
        return None
    try:
        result = subprocess.run(
            ["nvidia-smi", *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except Exception:
        return None
    output = (result.stdout or "").strip()
    return output or None


def _parse_meminfo_value(line: str) -> Optional[int]:
    parts = line.split()
    if len(parts) < 2:
        return None
    try:
        return int(parts[1])
    except ValueError:
        return None
