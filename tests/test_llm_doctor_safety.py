from __future__ import annotations

from pathlib import Path

from chappie_core.config import ChappieConfig, LLMConfig
from chappie_core.settings_store import DEFAULT_SETTINGS
from scripts import run_chappie


def test_llm_doctor_does_not_load_remote_model_by_default(monkeypatch, tmp_path: Path) -> None:
    config = ChappieConfig(
        llm=LLMConfig(provider="transformers", model_id="example-org/example-model")
    )
    state = {}
    saved = []

    monkeypatch.setattr(run_chappie, "LLM_DOCTOR_LOG_DIR", tmp_path / "doctor")
    monkeypatch.setattr(
        run_chappie,
        "_save_llm_doctor_state",
        lambda value: saved.append(value.copy()),
    )

    def fail_if_model_is_loaded(_config):
        raise AssertionError("remote model must not be loaded by startup doctor")

    monkeypatch.setattr(run_chappie, "build_llm", fail_if_model_is_loaded)

    run_chappie._run_llm_doctor(config, state)

    assert state["last_llm_doctor"]["status"] == "skipped"
    assert state["needs_llm_doctor"] is False
    assert saved


def test_startup_doctor_defaults_are_non_autonomous() -> None:
    assert DEFAULT_SETTINGS["llm_doctor_on_start"] is False
    assert DEFAULT_SETTINGS["llm_doctor_allow_download"] is False


def test_transformers_llm_defaults_to_local_only() -> None:
    from interfaces.transformers_llm import TransformersLLM

    llm = TransformersLLM("example-org/example-model")

    assert llm.allow_download is False
    assert llm.get_model_info()["allow_download"] is False
