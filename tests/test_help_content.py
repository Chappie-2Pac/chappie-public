from interfaces.help_content import render_help_detail, render_help_overview, render_status_bar


def test_help_overview_includes_topics():
    overview = render_help_overview("de")
    assert "A)" in overview
    assert "B)" in overview


def test_help_detail_lookup():
    detail = render_help_detail("A", "en")
    assert detail is not None
    assert "A) ANALYZE" in detail

    detail_alias = render_help_detail("workflow", "en")
    assert detail_alias is not None
    assert "B) WORKFLOW" in detail_alias


def test_help_detail_unknown():
    assert render_help_detail("zzz", "en") is None


def test_status_bar_main_context():
    bar = render_status_bar(
        "main",
        "de",
        {
            "llm_provider": "llama_cpp",
            "llm_device": "cuda",
            "ui_preset": "balanced",
            "auto_boost": True,
        },
    )
    lines = bar.splitlines()
    assert len(lines) == 5
    assert "Hauptmenue" in bar
    assert "LLM: llama_cpp/cuda" in bar
    assert "Kurzbefehle" in bar


def test_status_bar_settings_context_en():
    bar = render_status_bar(
        "settings",
        "en",
        {
            "llm_provider": "transformers",
            "llm_device": "auto",
            "ui_preset": "human",
            "auto_boost": False,
        },
    )
    lines = bar.splitlines()
    assert len(lines) == 5
    assert "Settings" in bar
    assert "Shortcuts" in bar
