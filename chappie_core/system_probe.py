from __future__ import annotations

import os
import shutil
import subprocess
import warnings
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
    return f"CPU: {one:.2f} {five:.2f} {fifteen:.2f}"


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
    """Probe GPU visibility separately from a usable CUDA runtime.

    ``nvidia-smi`` only proves that the host driver can see a GPU.  It does
    not prove that the selected Python runtime can initialize CUDA.  Keeping
    those facts separate prevents diagnostics and capability selection from
    silently treating a broken PyTorch CUDA installation as GPU-ready.
    """

    info: Dict[str, Optional[object]] = {
        "cuda_available": False,
        "hardware_visible": False,
        "torch_available": None,
        "torch_cuda_available": None,
        "cuda_runtime_error": None,
        "device_name": None,
        "memory_gb": None,
    }
    if use_torch:
        try:
            import torch
        except Exception as exc:
            info["torch_available"] = False
            info["cuda_runtime_error"] = f"PyTorch import failed: {exc}"
        else:
            info["torch_available"] = True
            try:
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    torch_cuda_available = bool(torch.cuda.is_available())
                if caught:
                    info["cuda_runtime_error"] = "; ".join(
                        str(item.message) for item in caught
                    )
            except Exception as exc:
                torch_cuda_available = False
                info["cuda_runtime_error"] = f"PyTorch CUDA probe failed: {exc}"
            info["torch_cuda_available"] = torch_cuda_available
            info["cuda_available"] = torch_cuda_available
            if torch_cuda_available:
                try:
                    info["device_name"] = torch.cuda.get_device_name(0)
                except Exception as exc:
                    info["cuda_runtime_error"] = f"CUDA device query failed: {exc}"

    output = _run_nvidia_smi(["--query-gpu=memory.total", "--format=csv,noheader,nounits"])
    if output:
        line = output.splitlines()[0].strip()
        try:
            memory_mb = float(line)
        except ValueError:
            memory_mb = None
        if memory_mb is not None:
            info["memory_gb"] = round(memory_mb / 1024.0, 2)
            info["hardware_visible"] = True

    # With no torch probe requested, retain the historical hardware-only
    # result for callers that explicitly ask for a driver-level probe.  When
    # torch was requested, ``cuda_available`` remains the usable runtime
    # result above, even if nvidia-smi can see the card.
    if not use_torch:
        info["cuda_available"] = bool(info["hardware_visible"])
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
