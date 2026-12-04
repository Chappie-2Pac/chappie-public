from __future__ import annotations

import sys
from types import SimpleNamespace

from scripts import run_chappie


def _torch(cuda_available: bool):
    return SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: cuda_available))


def test_cli_control_plane_is_available_without_gpu():
    assert "cli" in run_chappie.GPU_OPTIONAL_MODES


def test_run_gpu_gate_does_not_use_driver_visibility_for_torch(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torch(False))
    monkeypatch.setattr(run_chappie, "shutil", SimpleNamespace(which=lambda _name: "/usr/bin/nvidia-smi"))

    assert run_chappie._gpu_available(use_torch=True) is False


def test_run_gpu_gate_probes_ctranslate2_for_transcription(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "ctranslate2",
        SimpleNamespace(get_cuda_device_count=lambda: 0),
    )
    assert run_chappie._gpu_available(use_torch=False) is False

    monkeypatch.setitem(
        sys.modules,
        "ctranslate2",
        SimpleNamespace(get_cuda_device_count=lambda: 1),
    )
    assert run_chappie._gpu_available(use_torch=False) is True


def test_run_gpu_gate_probes_llama_accelerator_devices(monkeypatch):
    monkeypatch.setattr(run_chappie, "resolve_tool", lambda _name: "/tmp/llama-cli")

    class Result:
        returncode = 0
        stderr = ""
        stdout = "Available devices:\n  (none)"

    monkeypatch.setattr(run_chappie.subprocess, "run", lambda *args, **kwargs: Result())
    assert run_chappie._gpu_available(use_torch=False, llama_binary="llama-cli") is False

    Result.stdout = "Available devices:\n  CUDA0: Test GPU"
    assert run_chappie._gpu_available(use_torch=False, llama_binary="llama-cli") is True
