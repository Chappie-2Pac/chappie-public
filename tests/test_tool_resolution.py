from __future__ import annotations

from pathlib import Path

from chappie_core import tool_resolution


def _executable(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)


def test_project_venv_precedes_system_path(monkeypatch, tmp_path: Path) -> None:
    project = tmp_path / "project"
    system_bin = tmp_path / "system" / "bin"
    project_tool = project / ".venv" / "bin" / "cargo"
    system_tool = system_bin / "cargo"
    _executable(project_tool)
    _executable(system_tool)

    monkeypatch.setattr(tool_resolution, "ROOT", project)
    monkeypatch.setattr(tool_resolution.sys, "executable", str(system_bin / "python"))

    assert tool_resolution.resolve_tool("cargo") == str(project_tool)


def test_resolution_preserves_symlinked_active_venv_path(monkeypatch, tmp_path: Path) -> None:
    active_bin = tmp_path / "active-venv" / "bin"
    active_tool = active_bin / "llama-cli"
    _executable(active_tool)
    python_link = active_bin / "python"
    python_link.symlink_to("/usr/bin/python3.10")

    monkeypatch.setattr(tool_resolution, "ROOT", tmp_path / "no-project-venv")
    monkeypatch.setattr(tool_resolution.sys, "executable", str(python_link))

    assert tool_resolution.resolve_tool("llama-cli") == str(active_tool)
