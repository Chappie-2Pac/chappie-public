from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from chappie_core.connectors.base import ConnectorBase, ConnectorResult
from chappie_core.connectors.registry import register_connector

ROOT = Path(__file__).resolve().parents[2]


def _coerce_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _build_fetch_command(config: Dict[str, Any], *, defaults: Optional[Dict[str, Any]] = None) -> List[str]:
    payload: Dict[str, Any] = {}
    if defaults:
        payload.update(defaults)
    payload.update(config or {})

    cmd = [sys.executable, str(ROOT / "scripts" / "chappie_fetch.py")]

    task = str(payload.get("task") or "").strip()
    if task:
        cmd.extend(["--task", task])

    for source in _coerce_list(payload.get("sources")):
        cmd.extend(["--source", source])

    for term in _coerce_list(payload.get("search_terms")):
        cmd.extend(["--search-term", term])

    provider = str(payload.get("search_provider") or "").strip().lower()
    if provider:
        cmd.extend(["--search-provider", provider])

    if payload.get("searx_url"):
        cmd.extend(["--searx-url", str(payload.get("searx_url"))])
    if payload.get("qb_url"):
        cmd.extend(["--qb-url", str(payload.get("qb_url"))])
    if payload.get("qb_username"):
        cmd.extend(["--qb-username", str(payload.get("qb_username"))])
    if payload.get("qb_password"):
        cmd.extend(["--qb-password", str(payload.get("qb_password"))])
    if payload.get("qb_cli_command"):
        cmd.extend(["--qb-cli-command", str(payload.get("qb_cli_command"))])
    if payload.get("qb_cli_timeout"):
        cmd.extend(["--qb-cli-timeout", str(payload.get("qb_cli_timeout"))])
    if payload.get("qb_plugins"):
        cmd.extend(["--qb-plugins", str(payload.get("qb_plugins"))])
    if payload.get("qb_category"):
        cmd.extend(["--qb-category", str(payload.get("qb_category"))])
    if payload.get("qb_download_dir"):
        cmd.extend(["--qb-download-dir", str(payload.get("qb_download_dir"))])

    if payload.get("allow_torrents"):
        cmd.append("--allow-torrents")

    download = bool(payload.get("download", False))
    if download:
        cmd.append("--download-search-results")
    else:
        cmd.append("--no-download")

    download_backend = str(payload.get("download_backend") or "").strip().lower()
    if download_backend:
        cmd.extend(["--download-backend", download_backend])
    if payload.get("download_no_wait"):
        cmd.append("--download-no-wait")
    if payload.get("seed"):
        cmd.append("--seed")
    if payload.get("seed_ratio") is not None:
        cmd.extend(["--seed-ratio", str(payload.get("seed_ratio"))])
    if payload.get("seed_time_min") is not None:
        cmd.extend(["--seed-time-min", str(payload.get("seed_time_min"))])
    if payload.get("upload_kbps") is not None:
        cmd.extend(["--upload-kbps", str(payload.get("upload_kbps"))])
    if payload.get("download_max_bytes") is not None:
        cmd.extend(["--download-max-bytes", str(payload.get("download_max_bytes"))])
    if payload.get("download_cache_mode"):
        cmd.extend(["--download-cache-mode", str(payload.get("download_cache_mode"))])
    if payload.get("download_cache_dir"):
        cmd.extend(["--download-cache-dir", str(payload.get("download_cache_dir"))])

    if payload.get("transmission_host"):
        cmd.extend(["--transmission-host", str(payload.get("transmission_host"))])
    if payload.get("transmission_port") is not None:
        cmd.extend(["--transmission-port", str(payload.get("transmission_port"))])
    if payload.get("transmission_user"):
        cmd.extend(["--transmission-user", str(payload.get("transmission_user"))])
    if payload.get("transmission_pass"):
        cmd.extend(["--transmission-pass", str(payload.get("transmission_pass"))])

    if payload.get("workspace_root"):
        cmd.extend(["--workspace-root", str(payload.get("workspace_root"))])
    if payload.get("run_id"):
        cmd.extend(["--run-id", str(payload.get("run_id"))])

    for arg in _coerce_list(payload.get("extra_args")):
        cmd.append(arg)

    return cmd


@register_connector
class WebSearchConnector(ConnectorBase):
    name = "web_search"
    description = "Run web search and optional download via chappie_fetch."
    requires_network = True

    def run(self, *, dry_run: bool, **kwargs: Any) -> ConnectorResult:
        cmd = _build_fetch_command(self.config)
        if dry_run:
            return ConnectorResult(
                connector=self.name,
                status="dry_run",
                message="dry_run",
                data={"command": " ".join(cmd)},
            )
        result = subprocess.run(cmd, check=False)
        return ConnectorResult(
            connector=self.name,
            status="ok" if result.returncode == 0 else "error",
            message=f"exit_code={result.returncode}",
            data={"command": " ".join(cmd)},
        )
