from __future__ import annotations

from pathlib import Path

import pytest

from chappie_core.hub_server import (
    HubJobRegistry,
    _filter_pipeline_args,
    _resolve_hub_config,
)


def test_filter_pipeline_args_allows_pipeline_flags() -> None:
    args = [
        "--pipeline-task",
        "custom",
        "--pipeline-search-provider",
        "searxng",
        "--no-run-settings",
    ]
    filtered, errors = _filter_pipeline_args(args)
    assert not errors
    assert filtered == args


def test_filter_pipeline_args_rejects_unknown_flags() -> None:
    args = ["--pipeline-task", "custom", "--delete-all"]
    filtered, errors = _filter_pipeline_args(args)
    assert filtered == ["--pipeline-task", "custom"]
    assert errors


def test_resolve_hub_config_localhost_defaults() -> None:
    settings = {"hub_token": "token", "hub_require_token": True}
    config = _resolve_hub_config(settings, host="127.0.0.1", port=9001)
    assert config.host == "127.0.0.1"
    assert config.port == 9001
    assert config.token == "token"


def test_resolve_hub_config_rejects_remote_without_flag() -> None:
    settings = {"hub_token": "token", "hub_require_token": True}
    with pytest.raises(RuntimeError):
        _resolve_hub_config(settings, host="0.0.0.0", port=9001, allow_remote=False)


def test_job_registry_sanitizes_payload(tmp_path: Path) -> None:
    registry = HubJobRegistry(tmp_path)
    job = registry.create_job(
        "pipeline",
        {"token": "secret", "password": "pw", "access_pass": "pass", "safe": "ok"},
    )
    payload = job["payload"]
    assert payload["token"] == "***"
    assert payload["password"] == "***"
    assert payload["access_pass"] == "***"
    assert payload["safe"] == "ok"
