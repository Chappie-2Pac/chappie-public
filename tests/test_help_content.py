from interfaces.help_content import (
    HELP_TOPICS,
    list_help_keys,
    render_help_detail,
    render_help_overview,
    render_status_bar,
)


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


def test_help_aliases_have_distinct_hub_details_and_mistral_dispatch_alias():
    assert "HUB CLIENT" in render_help_detail("hub-client", "en")
    assert "HUB PAIRING" in render_help_detail("hub-pair", "en")
    assert render_help_detail("mistral-copilot", "en").startswith("I) MISTRAL")


def test_help_shortcut_letters_and_aliases_are_unique():
    letters = [topic.letter.lower() for topic in HELP_TOPICS]
    names = [name.lower() for topic in HELP_TOPICS for name in (topic.command, *topic.aliases)]

    assert len(letters) == len(set(letters))
    assert len(names) == len(set(names))
    assert len(list_help_keys()) == len(set(list_help_keys()))


def test_help_details_cover_advertised_builder_and_eval_shortcuts():
    assert render_help_detail("Y", "en").startswith("Y) PIPELINE BUILDER")
    assert render_help_detail("W", "en").startswith("W) WORKFLOW BUILDER")
    assert render_help_detail("U", "en").startswith("U) TRAINING EVAL")
    assert render_help_detail("V", "en").startswith("V) HUB")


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


def test_status_bar_main_advertises_dispatchable_builder_shortcuts():
    bar = render_status_bar("main", "en", {})

    assert "Y Pipeline Builder" in bar
    assert "W Workflow Builder" in bar
    assert "U Training Eval" in bar
