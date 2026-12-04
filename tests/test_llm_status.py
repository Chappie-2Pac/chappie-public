from types import SimpleNamespace

import chappie_core.llm_status as llm_status
from interfaces.help_content import render_status_bar


def _config(provider: str, **kwargs):
    values = {
        "provider": provider,
        "model_id": "mistralai/Mistral-7B-Instruct-v0.3",
        "model_path": None,
        "llama_cpp_binary": "llama-cli",
    }
    values.update(kwargs)
    return SimpleNamespace(llm=SimpleNamespace(**values))


def test_transformers_status_reports_missing_runtime(monkeypatch):
    monkeypatch.setattr(llm_status.importlib.util, "find_spec", lambda name: None)

    runtime = llm_status.inspect_llm_runtime(_config("transformers"))

    assert runtime == {
        "provider": "transformers",
        "state": "unavailable",
        "missing": ["transformers", "torch"],
    }
    bar = render_status_bar(
        "main",
        "de",
        {
            "llm_provider": "transformers",
            "llm_device": "cuda",
            "llm_runtime_state": runtime["state"],
            "llm_runtime_missing": runtime["missing"],
        },
    )
    assert "LLM: transformers/cuda (nicht verfügbar: transformers, torch)" in bar


def test_llama_status_requires_cli_and_model(monkeypatch):
    monkeypatch.setattr(llm_status, "resolve_tool", lambda _name: None)

    runtime = llm_status.inspect_llm_runtime(_config("llama_cpp"))

    assert runtime["state"] == "unavailable"
    assert runtime["missing"] == ["llama-cli", "model_path"]


def test_none_status_is_explicitly_disabled():
    runtime = llm_status.inspect_llm_runtime(_config("none"))

    assert runtime == {"provider": "none", "state": "disabled", "missing": []}
    assert llm_status.format_llm_status(
        {
            "llm_provider": "none",
            "llm_device": "auto",
            "llm_runtime_state": "disabled",
        },
        "en",
    ) == "none/auto (disabled)"
