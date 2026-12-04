import json

import pytest

from chappie_core.settings_store import (
    MAX_REASONING_TOKENS,
    get_pipeline_defaults,
    get_search_module,
    get_workflow_defaults,
    load_settings,
    parse_language_list,
    save_settings,
    SettingsLoadError,
    SettingsLoadWarning,
)


def test_load_settings_defaults(tmp_path):
    path = tmp_path / "settings.json"
    settings = load_settings(path)
    assert settings["language"] == "de"
    assert settings["model_languages"] == ["de", "en"]


def test_save_settings_preserves_unknown(tmp_path):
    path = tmp_path / "settings.json"
    save_settings({"language": "en", "profile": "jetson"}, path)
    settings = load_settings(path)
    assert settings["language"] == "en"
    assert settings["profile"] == "jetson"
    assert "model_languages" in settings


def test_parse_language_list():
    assert parse_language_list("de,en") == ["de", "en"]


def test_run_defaults_merge(tmp_path):
    path = tmp_path / "settings.json"
    save_settings(
        {
            "workflow_defaults": {"use_tools": True},
            "pipeline_defaults": {"mode": "full"},
        },
        path,
    )
    settings = load_settings(path)
    workflow_defaults = get_workflow_defaults(settings)
    pipeline_defaults = get_pipeline_defaults(settings)
    assert workflow_defaults["use_tools"] is True
    assert "auto_boost" in workflow_defaults
    assert pipeline_defaults["mode"] == "full"
    assert "quality" in pipeline_defaults


def test_workflow_reasoning_limit_rejects_unbounded_values():
    defaults = get_workflow_defaults(
        {"workflow_defaults": {"max_thinking_tokens": 100_000_000}}
    )
    assert defaults["max_thinking_tokens"] is None
    assert MAX_REASONING_TOKENS == 8192


def test_load_settings_normalizes_unbounded_reasoning_limits(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "reasoning_max_tokens_fast": 100_000,
                "reasoning_max_tokens_deep": "not-a-number",
            }
        ),
        encoding="utf-8",
    )

    settings = load_settings(path)

    assert settings["reasoning_max_tokens_fast"] is None
    assert settings["reasoning_max_tokens_deep"] is None


def test_strict_settings_loading_rejects_unbounded_reasoning_limits(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({"reasoning_max_tokens_fast": 100_000}),
        encoding="utf-8",
    )

    with pytest.warns(SettingsLoadWarning, match="reasoning_max_tokens_fast"):
        with pytest.raises(SettingsLoadError, match="reasoning_max_tokens_fast"):
            load_settings(path, strict=True)

    assert path.with_name("settings.json.invalid").exists()


def test_load_settings_normalizes_string_booleans_in_nested_defaults(tmp_path):
    path = tmp_path / "settings.json"
    save_settings(
        {
            "auto_boost": "false",
            "hub_allow_remote": "false",
            "network_policy": {
                "allow_https": "false",
                "allow_private": "true",
            },
            "pipeline_defaults": {
                "auto_batch": "false",
                "transcribe": "true",
            },
            "search_modules": {
                "searxng": {"enabled": "false"},
            },
        },
        path,
    )

    settings = load_settings(path)

    assert settings["auto_boost"] is False
    assert settings["hub_allow_remote"] is False
    assert settings["network_policy"]["allow_https"] is False
    assert settings["network_policy"]["allow_private"] is True
    assert settings["pipeline_defaults"]["auto_batch"] is False
    assert settings["pipeline_defaults"]["transcribe"] is True
    assert settings["search_modules"]["searxng"]["enabled"] is False

    # The public helpers also normalize callers that provide an in-memory
    # settings mapping instead of loading it from JSON first.
    assert get_pipeline_defaults({"pipeline_defaults": {"auto_batch": "false"}})[
        "auto_batch"
    ] is False
    module, enabled = get_search_module(
        {"search_modules": {"searxng": {"enabled": "false"}}},
        "searxng",
    )
    assert module["enabled"] is False
    assert enabled is False
    assert get_search_module(
        {"search_modules": {"searxng": "broken"}},
        "searxng",
    )[1] is False


def test_load_settings_recovers_malformed_numeric_values(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "llm_front_tool_max_calls": "not-a-number",
                "llm_front_history_limit": "NaN",
                "ui_sidebar_refresh_seconds": "inf",
                "pipeline_defaults": {"quality_min_chars": "broken"},
            }
        ),
        encoding="utf-8",
    )

    with pytest.warns(SettingsLoadWarning, match="llm_front_tool_max_calls"):
        settings = load_settings(path)

    assert settings["llm_front_tool_max_calls"] == 2
    assert settings["llm_front_history_limit"] == 12
    assert settings["ui_sidebar_refresh_seconds"] == 2.0
    assert settings["pipeline_defaults"]["quality_min_chars"] == 200
    assert path.with_name("settings.json.invalid").exists()


def test_load_settings_returns_independent_deep_default_copies(tmp_path):
    path = tmp_path / "missing-settings.json"

    first = load_settings(path)
    first["model_languages"].append("fr")
    first["access_guard_ca"]["default_scopes"].append("test.*")
    first["network_policy"]["allow_hosts"].append("example.test")
    first["search_modules"]["ftp_auto"]["seed_hosts"].append("example.test")
    first["pipeline_defaults"]["train_args"].append("--test")

    second = load_settings(path)
    assert second["model_languages"] == ["de", "en"]
    assert "test.*" not in second["access_guard_ca"]["default_scopes"]
    assert second["network_policy"]["allow_hosts"] == []
    assert "example.test" not in second["search_modules"]["ftp_auto"]["seed_hosts"]
    assert second["pipeline_defaults"]["train_args"] == []

    pipeline_defaults = get_pipeline_defaults({})
    pipeline_defaults["train_args"].append("--another-test")
    assert get_pipeline_defaults({})["train_args"] == []


def test_invalid_settings_are_warned_about_and_preserved_for_recovery(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "access_guard_enabled": "maybe",
                "network_policy": {"allow_https": "maybe"},
            }
        ),
        encoding="utf-8",
    )

    with pytest.warns(SettingsLoadWarning, match="needs recovery"):
        settings = load_settings(path)

    assert settings["access_guard_enabled"] is True
    assert settings["network_policy"]["allow_https"] is False
    recovery_path = path.with_name("settings.json.invalid")
    assert recovery_path.exists()
    assert json.loads(recovery_path.read_text(encoding="utf-8"))["access_guard_enabled"] == "maybe"


def test_corrupt_json_uses_local_only_recovery_and_strict_mode(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"access_guard_enabled":', encoding="utf-8")

    with pytest.warns(SettingsLoadWarning, match="could not parse JSON"):
        settings = load_settings(path)

    assert path.exists()
    assert path.with_name("settings.json.corrupt").exists()
    assert settings["access_guard_enabled"] is True
    assert settings["network_policy"]["allow_https"] is False
    assert settings["search_provider"] == "none"

    with pytest.raises(SettingsLoadError) as error:
        load_settings(path, strict=True)
    assert error.value.path == path
    assert error.value.recovery_path is not None
    assert not path.with_name("settings.json.corrupt.1").exists()
