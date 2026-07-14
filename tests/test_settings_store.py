from chappie_core.settings_store import (
    get_pipeline_defaults,
    get_workflow_defaults,
    load_settings,
    parse_language_list,
    save_settings,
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
