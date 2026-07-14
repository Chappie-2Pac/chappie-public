from __future__ import annotations

import argparse

import chappie_core.access_guard as access_guard
from chappie_core.access_guard import ensure_access_guard, hash_passphrase
from scripts import run_chappie


def _args(**kwargs) -> argparse.Namespace:
    defaults = dict(
        mode="cli",
        pipeline_search_provider=None,
        pipeline_download=False,
        pipeline_download_search_results=False,
    )
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def test_hash_access_passphrase_deterministic():
    first = hash_passphrase("secret", "salt")
    second = hash_passphrase("secret", "salt")
    assert first == second


def test_session_mode_does_not_persist(monkeypatch):
    settings = {"access_guard_enabled": True, "access_guard_mode": "session"}
    calls = {"saved": False}

    def _fake_save_settings(*args, **kwargs):
        calls["saved"] = True

    monkeypatch.setattr(access_guard, "save_settings", _fake_save_settings)
    ensure_access_guard(
        settings=settings,
        internet_enabled=True,
        passphrase="secret",
        allow_prompt=False,
        mode="session",
    )
    assert not calls["saved"]
    assert settings.get("access_guard_hash", "") == ""
    assert settings.get("_access_guard_session_hash")


def test_session_mode_reuse_without_prompt(monkeypatch):
    settings = {"access_guard_enabled": True, "access_guard_mode": "session"}
    ensure_access_guard(
        settings=settings,
        internet_enabled=True,
        passphrase="secret",
        allow_prompt=False,
        mode="session",
    )
    ensure_access_guard(
        settings=settings,
        internet_enabled=True,
        allow_prompt=False,
        mode="session",
    )


def test_internet_features_enabled_from_settings():
    settings = {"booster_enable_web": True, "search_provider": "none"}
    assert run_chappie._internet_features_enabled(_args(), settings)


def test_internet_features_enabled_from_pipeline():
    settings = {"booster_enable_web": False, "search_provider": "none"}
    args = _args(mode="llm-pipeline", pipeline_search_provider="searxng")
    assert run_chappie._internet_features_enabled(args, settings)


def test_internet_features_disabled():
    settings = {"booster_enable_web": False, "search_provider": "none"}
    assert not run_chappie._internet_features_enabled(_args(), settings)


def test_derived_session_passphrase(monkeypatch, tmp_path):
    module_path = tmp_path / "module.txt"
    module_path.write_text("chappie", encoding="utf-8")
    settings = {
        "access_guard_enabled": True,
        "access_guard_mode": "session",
        "access_guard_passphrase_mode": "derived",
        "access_guard_ca": {"enabled": False},
        "device_id": "test-device",
        "integrity_modules": [str(module_path)],
        "integrity_hash_algo": "sha256",
    }

    monkeypatch.setattr(access_guard, "save_settings", lambda *args, **kwargs: None)
    ensure_access_guard(
        settings=settings,
        internet_enabled=True,
        allow_prompt=False,
        mode="session",
    )
    assert settings.get("_access_guard_session_hash")
