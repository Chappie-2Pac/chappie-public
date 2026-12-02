from __future__ import annotations

import builtins
from types import SimpleNamespace

import pytest

import interfaces.cli as cli_module
from chappie_core.settings_store import get_pipeline_defaults, get_workflow_defaults
from interfaces.cli import ChappieCLI, MENU_ACTION_METHODS, MENU_SHORTCUT_METHODS
from interfaces.help_content import list_help_keys
from interfaces.start_menu import StartMenuItem, build_start_menu, render_start_menu


def _leaves(node: StartMenuItem):
    for child in node.children:
        if child.children:
            yield from _leaves(child)
        elif child.action:
            yield child


def _bare_cli() -> ChappieCLI:
    cli = object.__new__(ChappieCLI)
    cli.interface_manager = None
    cli.settings = {"language": "en"}
    cli._shutdown_requested = False
    cli.last_error = None
    return cli


class _TTY:
    def isatty(self) -> bool:
        return True


def test_every_start_menu_leaf_has_a_callable_dispatch_handler():
    leaves = list(_leaves(build_start_menu()))
    actions = {item.action for item in leaves}

    assert len(leaves) == 34
    assert actions == set(MENU_ACTION_METHODS)
    assert all(callable(getattr(ChappieCLI, name, None)) for name in MENU_ACTION_METHODS.values())


def test_every_help_shortcut_has_a_dispatch_handler():
    assert set(list_help_keys()) == set(MENU_SHORTCUT_METHODS)
    assert all(callable(getattr(ChappieCLI, name, None)) for name in MENU_SHORTCUT_METHODS.values())


def test_dispatch_matrix_invokes_each_leaf_without_running_side_effects(monkeypatch):
    cli = _bare_cli()
    called: list[str] = []
    for method_name in set(MENU_ACTION_METHODS.values()):
        monkeypatch.setattr(cli, method_name, lambda name=method_name: called.append(name))

    for action in MENU_ACTION_METHODS:
        assert cli._dispatch_menu_action(action) is None

    assert set(called) == set(MENU_ACTION_METHODS.values())


def test_rendered_menu_has_stable_navigation_for_both_languages():
    root = build_start_menu()
    for language in ("de", "en"):
        rendered, mapping = render_start_menu(language, node=root, show_navigation=True)
        assert mapping
        assert "back" in rendered.lower()
        assert "q" in rendered.lower()
        assert all(str(index) in mapping for index in range(1, len(root.children) + 1))


def test_unknown_menu_action_is_a_safe_noop():
    cli = _bare_cli()
    assert cli._dispatch_menu_action("does-not-exist") is None
    assert cli._shutdown_requested is False


def test_interactive_menu_matrix_visits_every_folder_and_leaf(monkeypatch):
    """Exercise the real start-menu navigation contract without side effects.

    The action implementations are replaced only after the real menu renderer
    and navigation loop have resolved each numbered path.  This catches stale
    numbering, broken ``back`` handling, duplicate/missing leaves, and the
    empty/unknown-input loop boundary while keeping network/process actions out
    of a unit test.
    """

    cli = _bare_cli()
    called: list[str] = []
    for method_name in set(MENU_ACTION_METHODS.values()):
        monkeypatch.setattr(
            cli,
            method_name,
            lambda name=method_name: called.append(name),
        )

    root = build_start_menu()
    expected: list[str] = []
    commands = ["", "not-a-choice"]
    for category_index, category in enumerate(root.children, start=1):
        commands.append(str(category_index))
        commands.extend(["", "not-a-choice"])
        for child_index, child in enumerate(category.children, start=1):
            commands.append(str(child_index))
            if child.action:
                expected.append(MENU_ACTION_METHODS[child.action])
        commands.append("back")
    commands.append("q")

    class _TTY:
        def isatty(self) -> bool:
            return True

    answers = iter(commands)
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))

    assert cli._run_start_menu() is None
    assert sorted(called) == sorted(expected)
    assert not list(answers)


@pytest.mark.parametrize("language", ["de", "en"])
def test_settings_menu_matrix_covers_values_edges_and_nested_back_paths(
    monkeypatch, language
):
    """Exercise every visible settings option with safe, local answers."""

    cli = _bare_cli()
    pending = {
        "language": language,
        "llm_front_enabled": False,
        "pipeline_defaults": get_pipeline_defaults({}),
        "workflow_defaults": get_workflow_defaults({}),
        "network_policy": {},
    }

    def run(method_name: str, answers: list[str]) -> None:
        remaining = iter(answers)
        monkeypatch.setattr(builtins, "input", lambda _prompt: next(remaining))
        getattr(cli, method_name)(pending)
        assert not list(remaining), method_name

    run(
        "_run_behavior_settings",
        [
            "",
            "999",
            "1",
            "en",
            "2",
            "de,en",
            "3",
            "4",
            "5",
            "6",
            "7",
            "0",
            "8",
            "-1",
            "9",
        ],
    )
    run("_run_capability_settings", ["", "999", "1", "2", "3", "0", "4", "-1", "5"])
    run(
        "_run_feature_settings",
        [
            "",
            "999",
            "1",
            "2",
            "searxng",
            "3",
            "http://127.0.0.1:8080",
            "4",
            "5",
            "6",
            "7",
        ],
    )
    pending["llm_front_enabled"] = True
    run("_run_feature_settings", ["4", "7"])

    run(
        "_run_run_settings",
        [
            "",
            "999",
            "1",
            "",
            "999",
            "1",
            "2",
            "3",
            "fast",
            "4",
            "0",
            "5",
            "not-a-float",
            "6",
            "2",
            "1",
            "2",
            "3",
            "auto",
            "4",
            "5",
            "",
            "6",
            "7",
            "deu",
            "8",
            "9",
            "0",
            "10",
            "not-a-number",
            "11",
            "",
            "12",
            "13",
            "",
            "14",
            "15",
            "stub",
            "16",
            "17",
            "deep",
            "18",
            "safe",
            "19",
            "",
            "20",
            "21",
            "22",
            "max-performance",
            "23",
            "",
            "24",
            "25",
            "26",
            "",
            "27",
            "0",
            "28",
            "/tmp/example-source",
            "29",
            "3",
        ],
    )

    run(
        "_run_advanced_settings",
        [
            "",
            "999",
            "1",
            "2",
            "3",
            "4",
            "5",
            "6",
            "7",
            "8",
            "9",
            "10",
            "11",
            "12",
            "0",
            "13",
            "-1",
            "14",
            "15",
            "16",
            "5",
            "17",
            "18",
            "",
            "999",
            "1",
            "local-only",
            "2",
            "3",
            "4",
            "5",
            "6",
            "7",
            "8",
            "example.com, ",
            "9",
            "bad.example",
            "10",
            "80,443,abc",
            "11",
            "22,",
            "12",
            "13",
            "14",
            "19",
            "",
            "999",
            "1",
            "code",
            "2",
            "docs.md",
            "3",
            "code.md",
            "4",
            "custom.md",
            "5",
            "20",
        ],
    )


def test_settings_save_and_cancel_are_distinct(monkeypatch):
    cli = _bare_cli()
    cli.core = SimpleNamespace(
        config=SimpleNamespace(llm=SimpleNamespace(provider="none", device="cpu"))
    )
    cli.settings = {"language": "en", "advanced_mode": False}
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    saved: list[dict] = []
    monkeypatch.setattr(cli_module, "save_settings", lambda value: saved.append(value))
    monkeypatch.setattr(cli_module, "load_settings", lambda: {"language": "en"})

    answers = iter(["5", "7"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    cli._run_settings_menu()
    assert len(saved) == 1
    assert saved[0]["advanced_mode"] is True

    saved.clear()
    cli.settings = {"language": "en", "advanced_mode": False}
    answers = iter(["5", "8"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    cli._run_settings_menu()
    assert saved == []
