#!/usr/bin/env python3
"""
Download Mistral models locally (Hugging Face snapshot).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

from chappie_core.access_guard import ensure_access_guard
from chappie_core.log_router import LogRouter
from chappie_core.settings_store import load_settings
from chappie_core.network_policy import load_network_policy
from chappie_core.access_guard_ca import build_usage_callback


MODEL_ALIASES = {
    "mistral-7b-instruct": "mistralai/Mistral-7B-Instruct-v0.3",
    "mistral-7b": "mistralai/Mistral-7B-v0.3",
    "mixtral-8x7b-instruct": "mistralai/Mixtral-8x7B-Instruct-v0.1",
}


def _ensure_module(module_name: str, pip_name: str, auto_install: bool) -> None:
    try:
        __import__(module_name)
        return
    except Exception:
        if not auto_install:
            raise RuntimeError(f"Missing dependency: {module_name}. Install {pip_name}.")
    cmd = [sys.executable, "-m", "pip", "install", pip_name]
    subprocess.check_call(cmd)


def _ensure_hf(auto_install: bool) -> None:
    _ensure_module("huggingface_hub", "huggingface_hub>=0.23.0", auto_install)


def _install_llm_deps(auto_install: bool) -> None:
    if not auto_install:
        return
    cmd = [sys.executable, "-m", "pip", "install", "transformers>=4.38", "bitsandbytes"]
    subprocess.check_call(cmd)


def _default_dest(model_id: str) -> Path:
    safe = model_id.replace("/", "__")
    return Path("storage") / "models" / safe


def _resolve_hf_endpoint() -> str:
    return str(
        os.environ.get("HF_ENDPOINT")
        or os.environ.get("HUGGINGFACE_HUB_ENDPOINT")
        or os.environ.get("HUGGINGFACE_HUB_BASE_URL")
        or "https://huggingface.co"
    )


def _update_config(config_path: Path, model_path: Path) -> bool:
    if config_path.exists():
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    else:
        payload = {
            "llm": {
                "provider": "transformers",
                "quantization": "4bit",
            }
        }
    llm = payload.get("llm") or {}
    llm["model_id"] = str(model_path)
    payload["llm"] = llm
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    return True


def _snapshot_download(
    model_id: str,
    dest: Path,
    *,
    revision: Optional[str],
    token: Optional[str],
    local_only: bool,
) -> Path:
    from huggingface_hub import snapshot_download

    dest.mkdir(parents=True, exist_ok=True)
    path = snapshot_download(
        repo_id=model_id,
        local_dir=dest,
        revision=revision,
        token=token,
        local_files_only=local_only,
    )
    return Path(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Mistral models")
    parser.add_argument("--model", default="mistral-7b-instruct", choices=MODEL_ALIASES.keys())
    parser.add_argument("--repo-id", help="Override Hugging Face repo id")
    parser.add_argument("--dest", help="Destination directory")
    parser.add_argument("--revision", help="Optional HF revision/tag")
    parser.add_argument("--token", help="HF token (or use HF_TOKEN env var)")
    parser.add_argument(
        "--no-install-deps",
        action="store_true",
        help="Do not auto-install huggingface_hub",
    )
    parser.add_argument(
        "--install-llm-deps",
        action="store_true",
        help="Also install transformers + bitsandbytes",
    )
    parser.add_argument(
        "--set-config",
        action="store_true",
        help="Update storage/config.json to use the local model path",
    )
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="Do not reach the network; use local files only",
    )
    parser.add_argument("--access-pass", help="Access guard passphrase")
    parser.add_argument(
        "--access-guard-mode",
        choices=["persistent", "session"],
        help="Access guard mode (persistent/session)",
    )
    args = parser.parse_args()
    settings = load_settings()
    log_router = LogRouter.from_settings(settings)
    internet_enabled = not args.local_only or not args.no_install_deps or args.install_llm_deps
    ensure_access_guard(
        settings=settings,
        internet_enabled=internet_enabled,
        passphrase=args.access_pass,
        mode=args.access_guard_mode,
    )
    cert_id = os.environ.get("CHAPPIE_ACCESS_CERT")
    usage_callback = build_usage_callback(settings, cert_id)
    policy = load_network_policy(
        settings,
        security_logger=log_router.log_security,
        usage_callback=usage_callback,
    )
    if not args.local_only:
        safe_url, reason = policy.check_url(
            _resolve_hf_endpoint(),
            context="mistral_download",
            action="network.download",
        )
        if not safe_url:
            raise RuntimeError(f"Download blocked by network policy: {reason}")

    _ensure_hf(auto_install=not args.no_install_deps)
    _install_llm_deps(auto_install=args.install_llm_deps)

    model_id = args.repo_id or MODEL_ALIASES[args.model]
    dest = Path(args.dest) if args.dest else _default_dest(model_id)
    token = args.token or None
    path = _snapshot_download(
        model_id,
        dest,
        revision=args.revision,
        token=token,
        local_only=args.local_only,
    )
    print(f"[Mistral] Downloaded: {model_id}")
    print(f"[Mistral] Path: {path}")

    if args.set_config:
        config_path = Path("storage") / "config.json"
        if _update_config(config_path, path):
            print(f"[Mistral] Updated config: {config_path}")


if __name__ == "__main__":
    main()
