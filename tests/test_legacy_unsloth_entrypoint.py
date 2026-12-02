from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace


REPO_ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = REPO_ROOT / "custom-llm-lab/data_curator/train_mistral_unsloth.py"


def _load_entrypoint():
    spec = importlib.util.spec_from_file_location("legacy_train_unsloth_test", ENTRYPOINT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_import_does_not_load_optional_training_dependencies():
    code = """
import runpy
import sys
runpy.run_path(
    'custom-llm-lab/data_curator/train_mistral_unsloth.py',
    run_name='legacy_train_import_test',
)
names = ('unsloth', 'datasets', 'torch', 'trl', 'transformers')
loaded = [name for name in names if name in sys.modules]
print(loaded)
assert not loaded, loaded
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "[]" in result.stdout


def test_help_is_available_without_starting_training():
    result = subprocess.run(
        [sys.executable, str(ENTRYPOINT), "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "legacy compatibility entrypoint" in output
    assert "scripts/train_unsloth.py" in output
    assert "--model-id" in output
    assert "--allow-download" in output
    assert "No model download is enabled by default" in output


def test_legacy_aliases_and_safe_defaults_are_forwarded():
    module = _load_entrypoint()
    forwarded = module._build_canonical_argv(
        ["--model-name", "/tmp/model", "--data-path", "dataset.jsonl", "--no-packing"]
    )

    assert "--model-id" in forwarded
    assert "/tmp/model" in forwarded
    assert "--dataset" in forwarded
    assert "dataset.jsonl" in forwarded
    assert "--no-packing" not in forwarded
    assert "--packing" not in forwarded
    assert "--allow-download" not in forwarded
    assert forwarded[forwarded.index("--determinism") + 1] == "soft"


def test_main_delegates_to_canonical_trainer(monkeypatch):
    module = _load_entrypoint()
    captured: dict[str, list[str]] = {}

    def fake_main():
        captured["argv"] = list(sys.argv)

    fake_trainer = SimpleNamespace(
        __file__=str(REPO_ROOT / "scripts/train_unsloth.py"),
        main=fake_main,
    )
    monkeypatch.setattr(module, "_load_canonical_trainer", lambda: fake_trainer)

    module.main(["--model-id", "/tmp/model", "--dataset", "/tmp/data.jsonl"])

    assert captured["argv"][0].endswith("scripts/train_unsloth.py")
    assert "--model-id" in captured["argv"]
    assert "/tmp/model" in captured["argv"]
    assert "--dataset" in captured["argv"]
    assert "/tmp/data.jsonl" in captured["argv"]
