from __future__ import annotations

from pathlib import Path

import pytest

from scripts import train_transformers, train_unsloth


def test_sdpa_override_changes_global_kernel_state_when_supported():
    torch = pytest.importorskip("torch")
    if not hasattr(torch.backends, "cuda"):
        pytest.skip("PyTorch CUDA backend is unavailable")
    controls = (
        "flash_sdp_enabled",
        "math_sdp_enabled",
        "mem_efficient_sdp_enabled",
    )
    if not all(hasattr(torch.backends.cuda, name) for name in controls):
        pytest.skip("PyTorch exposes only legacy SDPA context-manager controls")

    original = {name: bool(getattr(torch.backends.cuda, name)()) for name in controls}
    try:
        for module in (train_unsloth, train_transformers):
            assert module._configure_sdpa_kernel("math") is None
            assert torch.backends.cuda.flash_sdp_enabled() is False
            assert torch.backends.cuda.math_sdp_enabled() is True
            assert torch.backends.cuda.mem_efficient_sdp_enabled() is False
    finally:
        torch.backends.cuda.enable_flash_sdp(original["flash_sdp_enabled"])
        torch.backends.cuda.enable_math_sdp(original["math_sdp_enabled"])
        torch.backends.cuda.enable_mem_efficient_sdp(original["mem_efficient_sdp_enabled"])


def test_unsloth_portable_model_reference_and_adapter_rewrite(tmp_path: Path):
    repo_root = tmp_path / "repo"
    model_dir = repo_root / "storage" / "models" / "Qwen"
    model_dir.mkdir(parents=True)
    output_dir = tmp_path / "adapter"
    output_dir.mkdir()
    (output_dir / "adapter_config.json").write_text(
        '{"base_model_name_or_path": "PLACEHOLDER"}\n', encoding="utf-8"
    )

    absolute = str(model_dir)
    portable = train_unsloth._rewrite_adapter_model_reference(
        output_dir, absolute, repo_root
    )

    assert portable == "storage/models/Qwen"
    assert "storage/models/Qwen" in (output_dir / "adapter_config.json").read_text(
        encoding="utf-8"
    )


def test_transformers_cuda_oom_detection_is_specific() -> None:
    assert train_transformers._is_cuda_oom(RuntimeError("CUDA out of memory"))
    assert train_transformers._is_cuda_oom(RuntimeError("CUDA error: out of memory"))
    assert not train_transformers._is_cuda_oom(RuntimeError("dataset is out of memory"))
