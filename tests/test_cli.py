from __future__ import annotations

import builtins
from types import SimpleNamespace

import pytest

import interfaces.cli as cli_module
from interfaces.cli import ChappieCLI
from interfaces.start_menu import build_start_menu, render_start_menu


class _TTY:
    def isatty(self) -> bool:
        return True


def _bare_cli() -> ChappieCLI:
    cli = object.__new__(ChappieCLI)
    cli.interface_manager = None
    cli.settings = {"language": "en"}
    cli._shutdown_requested = False
    cli.last_error = None
    return cli


def test_start_menu_exit_propagates_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    item = SimpleNamespace(children=[], action="exit")

    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(
        cli_module,
        "render_start_menu",
        lambda *args, **kwargs: ("menu", {"1": item}),
    )
    monkeypatch.setattr(builtins, "input", lambda prompt: "1")

    def request_shutdown() -> bool:
        cli._shutdown_requested = True
        return True

    monkeypatch.setattr(cli, "_request_shutdown", request_shutdown)

    assert cli._handle_command("start") == "shutdown"


def test_start_menu_eof_returns_without_fatal_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()

    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(
        cli_module,
        "render_start_menu",
        lambda *args, **kwargs: ("menu", {}),
    )

    def eof(prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr(builtins, "input", eof)

    assert cli._run_start_menu() is None
    assert cli.last_error is None


def test_start_menu_ctrl_c_returns_to_parent_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()

    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(
        cli_module,
        "render_start_menu",
        lambda *args, **kwargs: ("menu", {}),
    )

    def interrupt(prompt: str) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr(builtins, "input", interrupt)

    assert cli._run_start_menu() is None
    assert cli._shutdown_requested is False


def test_menu_dispatch_ctrl_c_is_local_to_the_menu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()

    def interrupt() -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_run_docs_shortcut", interrupt)

    assert cli._dispatch_menu_action("docs") is None
    assert cli._shutdown_requested is False


def test_start_menu_exit_decline_keeps_menu_open(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    item = SimpleNamespace(children=[], action="exit")
    calls = iter(["1", "q"])

    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(
        cli_module,
        "render_start_menu",
        lambda *args, **kwargs: ("menu", {"1": item}),
    )
    monkeypatch.setattr(builtins, "input", lambda prompt: next(calls))
    monkeypatch.setattr(cli, "_request_shutdown", lambda: False)

    assert cli._run_start_menu() is None
    assert cli._shutdown_requested is False


def test_nested_command_eof_is_handled_as_submenu_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()

    def eof() -> None:
        raise EOFError

    monkeypatch.setattr(cli, "_run_settings_menu", eof)

    assert cli._handle_command("settings") is True


def test_settings_submenus_accept_q_as_back(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    monkeypatch.setattr(builtins, "input", lambda prompt: "q")

    pending = {"language": "en"}
    cli._run_behavior_settings(pending)

    assert pending == {"language": "en"}


def test_cli_does_not_replay_historical_task_notifications(monkeypatch: pytest.MonkeyPatch) -> None:
    historical = SimpleNamespace(task_id="task_old", status="failed")
    running = SimpleNamespace(task_id="task_live", status="running")

    class FakeTaskManager:
        def __init__(self, **kwargs):
            self.records = [historical, running]

        def list_tasks(self):
            return list(self.records)

    monkeypatch.setattr(cli_module, "TaskManager", FakeTaskManager)
    cli = ChappieCLI(core=SimpleNamespace())

    assert "task_old" in cli._completed_task_ids
    assert "task_live" not in cli._completed_task_ids


def test_workflow_menu_uses_safe_non_llm_batch(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    cli.core = SimpleNamespace(
        config=SimpleNamespace(llm=SimpleNamespace(provider="none", device="cpu"))
    )
    captured = {}
    monkeypatch.setattr(
        cli,
        "_spawn_run_chappie_async",
        lambda args, label: captured.update(args=args, label=label),
    )

    cli._run_workflow_shortcut()

    assert "--workflow-skip-llm" in captured["args"]
    assert "LLM experimental steps skipped" in captured["label"]


def test_auto_boost_does_not_load_llm_when_answer_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    cli.core = SimpleNamespace(memory_manager=None)
    cli.settings.update({"auto_boost_llm_answer": False, "auto_boost_show_prompt": False})
    cli._get_boost_llm = lambda: (_ for _ in ()).throw(AssertionError("LLM must stay lazy"))
    monkeypatch.setattr(
        cli_module,
        "run_booster",
        lambda prompt, **kwargs: {
            "boosted": {"boosted_prompt": "", "warnings": [], "missing_info": [], "assumptions": []}
        },
    )

    assert cli._run_auto_boost("unknown command") is False


@pytest.mark.parametrize(
    ("command", "method_name"),
    [
        ("analyze", "_run_analyze_prompt"),
        ("workflow", "_run_workflow_shortcut"),
        ("pipeline", "_run_pipeline_shortcut"),
        ("memory", "_run_memory_shortcut"),
        ("artifacts", "_run_artifacts_shortcut"),
        ("builder", "_run_builder_shortcut"),
        ("docs", "_run_docs_shortcut"),
    ],
)
def test_full_command_aliases_dispatch_to_menu_actions(
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    method_name: str,
) -> None:
    cli = _bare_cli()
    called: list[str] = []
    monkeypatch.setattr(cli, method_name, lambda: called.append(method_name))

    assert cli._handle_command(command) is True
    assert called == [method_name]


def test_hub_pair_menu_can_return_without_running_action(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    cli.core = SimpleNamespace(
        config=SimpleNamespace(
            llm=SimpleNamespace(provider="none", model_id="", device="cpu"),
        )
    )
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(builtins, "input", lambda prompt: "q")
    calls = []
    monkeypatch.setattr(cli_module.subprocess, "run", lambda *args, **kwargs: calls.append(args))

    cli._run_hub_pair()

    assert calls == []


def test_hub_pair_menu_ctrl_c_returns_to_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    cli.core = SimpleNamespace(
        config=SimpleNamespace(
            llm=SimpleNamespace(provider="none", model_id="", device="cpu"),
        )
    )
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())

    def interrupt(prompt: str) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr(builtins, "input", interrupt)

    cli._run_hub_pair()


def test_training_eval_empty_input_returns_without_spawning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    cli.core = SimpleNamespace(
        config=SimpleNamespace(
            llm=SimpleNamespace(provider="none", model_id="", device="cpu"),
        )
    )
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    answers = iter(["", "", "", "", "n"])
    monkeypatch.setattr(builtins, "input", lambda prompt: next(answers))
    spawned = []
    monkeypatch.setattr(cli, "_spawn_run_chappie", lambda args: spawned.append(args))

    cli._run_training_eval()

    assert spawned == []


def test_system_menu_shortcuts_match_global_shortcuts() -> None:
    root = build_start_menu()
    system = next(item for item in root.children if item.title["en"] == "System")
    rendered, mapping = render_start_menu("en", node=system, show_navigation=True)

    assert "Chappie Hub Server (V)" in rendered
    assert "Chappie Hub Client (V)" not in rendered
    assert mapping["v"].action == "hub"


@pytest.mark.parametrize(
    ("letter", "method_name"),
    [
        ("Y", "_run_pipeline_builder"),
        ("W", "_run_workflow_builder"),
        ("U", "_run_training_eval"),
        ("V", "_run_hub_server"),
    ],
)
def test_help_advertised_menu_shortcuts_dispatch(
    monkeypatch: pytest.MonkeyPatch,
    letter: str,
    method_name: str,
) -> None:
    cli = _bare_cli()
    called: list[str] = []
    monkeypatch.setattr(cli, method_name, lambda: called.append(method_name))

    assert cli._handle_menu_shortcut(letter) is True
    assert called == [method_name]
