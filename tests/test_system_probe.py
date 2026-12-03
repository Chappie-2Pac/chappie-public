from __future__ import annotations

import sys
from types import SimpleNamespace

from chappie_core import system_probe
from chappie_core.pipeline_preflight import PipelinePreflight


def _fake_torch(cuda_available: bool):
    cuda = SimpleNamespace(
        is_available=lambda: cuda_available,
        get_device_name=lambda _index: "Test GPU",
    )
    return SimpleNamespace(cuda=cuda)


def test_detect_gpu_does_not_promote_driver_visibility_to_torch_cuda(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _fake_torch(False))
    monkeypatch.setattr(system_probe, "_run_nvidia_smi", lambda _args: "6144")

    info = system_probe.detect_gpu()

    assert info["hardware_visible"] is True
    assert info["torch_available"] is True
    assert info["torch_cuda_available"] is False
    assert info["cuda_available"] is False
    assert info["memory_gb"] == 6.0


def test_detect_gpu_reports_usable_torch_cuda(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _fake_torch(True))
    monkeypatch.setattr(system_probe, "_run_nvidia_smi", lambda _args: "6144")

    info = system_probe.detect_gpu()

    assert info["hardware_visible"] is True
    assert info["torch_cuda_available"] is True
    assert info["cuda_available"] is True
    assert info["device_name"] == "Test GPU"


def test_pipeline_preflight_does_not_accept_nvidia_smi_as_cuda_runtime(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _fake_torch(False))

    assert PipelinePreflight(settings={})._default_gpu_checker() is False
