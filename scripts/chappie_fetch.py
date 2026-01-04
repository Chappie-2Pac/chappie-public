#!/usr/bin/env python3
"""
Fetch data via search + download using Chappie pipelines (search/download only).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.access_guard import ensure_access_guard
from chappie_core.log_router import LogRouter
from chappie_core.network_policy import load_network_policy
from chappie_core.access_guard_ca import build_usage_callback
from chappie_core.settings_store import (
    get_pipeline_defaults,
    get_search_module,
    load_settings,
    normalize_language,
)
from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chappie Fetcher (search + download)")
    parser.add_argument("--task", default="fetch", help="Task label for this fetch run")
    parser.add_argument("--source", action="append", help="Source URL or magnet (repeatable)")
    parser.add_argument("--search-term", action="append", help="Search term (repeatable)")
    parser.add_argument(
        "--search-provider",
        choices=[
            "none",
            "searxng",
            "duckduckgo",
            "openweb",
            "qbittorrent",
            "qbittorrent-cli",
            "qbittorrent_cli",
            "qb-cli",
            "qbt",
        ],
        help="Search provider (default from settings)",
    )
    parser.add_argument("--searx-url", help="SearxNG base URL")
    parser.add_argument("--qb-url", help="qBittorrent Web API URL")
    parser.add_argument("--qb-username", help="qBittorrent username")
    parser.add_argument("--qb-password", help="qBittorrent password")
    parser.add_argument(
        "--qb-cli-command",
        help="qBittorrent CLI command template (use {term} placeholder)",
    )
    parser.add_argument("--qb-cli-timeout", type=int, help="qBittorrent CLI timeout in seconds")
    parser.add_argument("--qb-plugins", default="all", help="qBittorrent plugins")
    parser.add_argument("--qb-category", default="all", help="qBittorrent category")
    parser.add_argument("--qb-download-dir", help="qBittorrent download directory")
    parser.add_argument("--allow-torrents", action="store_true", help="Allow torrent downloads")
    parser.add_argument(
        "--download-backend",
        choices=["auto", "aria2c", "transmission", "qbittorrent"],
        default="auto",
        help="Download backend for magnets",
    )
    parser.add_argument(
        "--download-no-wait",
        action="store_true",
        help="Do not wait for downloads to finish",
    )
    parser.add_argument("--seed", action="store_true", help="Allow seeding after download")
    parser.add_argument("--seed-ratio", type=float, help="Seed ratio limit (default: 0.02)")
    parser.add_argument("--seed-time-min", type=int, help="Seed time limit in minutes (default: 15)")
    parser.add_argument("--upload-kbps", type=int, help="Upload limit in KB/s (default: 200)")
    parser.add_argument(
        "--download-max-bytes",
        type=int,
        help="Max bytes per download (default: 50MB, 0 = unlimited)",
    )
    parser.add_argument(
        "--download-cache-mode",
        choices=["off", "bridge", "cache"],
        default="off",
        help="Cache bridge mode (off/bridge)",
    )
    parser.add_argument(
        "--download-cache-dir",
        help="Cache directory for HTTP downloads",
    )
    parser.add_argument("--transmission-host", help="Transmission RPC host")
    parser.add_argument("--transmission-port", type=int, help="Transmission RPC port")
    parser.add_argument("--transmission-user", help="Transmission RPC username")
    parser.add_argument("--transmission-pass", help="Transmission RPC password")
    parser.add_argument("--workspace-root", help="Workspace root (default: storage/pipelines)")
    parser.add_argument("--run-id", help="Reuse/force a run id")
    parser.add_argument("--no-download", action="store_true", help="Disable downloads")
    parser.add_argument("--download-search-results", action="store_true", help="Download search URLs")
    parser.add_argument("--access-pass", help="Access guard passphrase")
    parser.add_argument(
        "--access-guard-mode",
        choices=["persistent", "session"],
        default=None,
        help="Access guard mode (session/persistent)",
    )
    return parser.parse_args()


def _resolve_provider(args: argparse.Namespace, settings: dict, terms: List[str]) -> str:
    if args.search_provider:
        provider = str(args.search_provider).lower()
        if provider in {"qbittorrent_cli", "qb-cli", "qbt"}:
            return "qbittorrent-cli"
        return provider
    if not terms:
        return "none"
    provider = str(settings.get("search_provider", "duckduckgo") or "duckduckgo").lower()
    if provider in {"none", ""}:
        return "duckduckgo"
    _, module_enabled = get_search_module(settings, provider)
    if provider not in {"none", ""} and not module_enabled:
        return "none"
    return provider


def _coalesce_value(*values: object) -> Optional[object]:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _coalesce_int(*values: object) -> Optional[int]:
    for value in values:
        if value is None:
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def _apply_defaults(args: argparse.Namespace, defaults: dict) -> None:
    if args.download_backend == "auto":
        backend = str(defaults.get("download_backend", "") or "").strip().lower()
        if backend in {"auto", "aria2c", "transmission", "qbittorrent"}:
            args.download_backend = backend
    if not args.download_no_wait:
        wait_flag = defaults.get("download_wait")
        if wait_flag is False:
            args.download_no_wait = True
    if not args.seed and defaults.get("download_seed", False):
        args.seed = True
    if args.seed_ratio is None:
        ratio = defaults.get("download_seed_ratio")
        if isinstance(ratio, (int, float)):
            args.seed_ratio = float(ratio)
    if args.seed_time_min is None:
        minutes = defaults.get("download_seed_time_min")
        if isinstance(minutes, int):
            args.seed_time_min = minutes
    if args.upload_kbps is None:
        kbps = defaults.get("download_upload_kbps")
        if isinstance(kbps, int):
            args.upload_kbps = kbps
    if args.download_max_bytes is None:
        max_bytes = defaults.get("download_max_bytes")
        if isinstance(max_bytes, int):
            args.download_max_bytes = max_bytes
    if args.download_cache_mode == "off":
        mode = str(defaults.get("download_cache_mode", "") or "").strip().lower()
        if mode:
            args.download_cache_mode = mode
    if not args.download_cache_dir:
        cache_dir = str(defaults.get("download_cache_dir", "") or "").strip()
        if cache_dir:
            args.download_cache_dir = cache_dir
    if not args.transmission_host:
        host = str(defaults.get("transmission_host", "") or "").strip()
        if host:
            args.transmission_host = host
    if args.transmission_port is None:
        port = defaults.get("transmission_port")
        if isinstance(port, int):
            args.transmission_port = port
    if not args.transmission_user:
        user = str(defaults.get("transmission_user", "") or "").strip()
        if user:
            args.transmission_user = user
    if not args.transmission_pass:
        password = str(defaults.get("transmission_pass", "") or "").strip()
        if password:
            args.transmission_pass = password


def main() -> int:
    args = parse_args()
    settings = load_settings()
    pipeline_defaults = get_pipeline_defaults(settings)
    _apply_defaults(args, pipeline_defaults)
    language = normalize_language(settings.get("language", "de"))
    log_router = LogRouter.from_settings(settings)

    sources = [item for item in (args.source or []) if str(item).strip()]
    terms = [item for item in (args.search_term or []) if str(item).strip()]
    provider = _resolve_provider(args, settings, terms)

    internet_enabled = provider not in {"none", ""} or any(
        str(src).startswith(("http://", "https://", "magnet:")) for src in sources
    )
    ensure_access_guard(
        settings=settings,
        internet_enabled=internet_enabled,
        passphrase=args.access_pass,
        mode=args.access_guard_mode,
    )
    cert_id = os.environ.get("CHAPPIE_ACCESS_CERT")
    usage_callback = build_usage_callback(settings, cert_id)
    network_policy = load_network_policy(
        settings,
        security_logger=log_router.log_security,
        usage_callback=usage_callback,
    )

    spec = PipelineSpec(
        task=args.task,
        search_terms=terms,
        sources=sources,
    )
    spec.network_policy = network_policy
    spec.event_callback = log_router.handle_pipeline_event
    spec.steps = ["search", "download"]
    if args.workspace_root:
        spec.workspace_root = Path(args.workspace_root)
    if args.run_id:
        spec.run_id = args.run_id
    spec.search_provider = provider
    searx_module, _ = get_search_module(settings, "searxng")
    spec.searx_url = _coalesce_value(
        args.searx_url, searx_module.get("url"), settings.get("searx_url")
    )
    qb_module, _ = get_search_module(settings, "qbittorrent")
    spec.qb_url = _coalesce_value(args.qb_url, qb_module.get("url"), settings.get("qb_url"))
    spec.qb_username = _coalesce_value(
        args.qb_username, qb_module.get("username"), settings.get("qb_username")
    )
    spec.qb_password = _coalesce_value(
        args.qb_password, qb_module.get("password"), settings.get("qb_password")
    )
    spec.qb_plugins = _coalesce_value(
        args.qb_plugins, qb_module.get("plugins"), settings.get("qb_plugins")
    ) or "all"
    spec.qb_category = _coalesce_value(
        args.qb_category, qb_module.get("category"), settings.get("qb_category")
    ) or "all"
    qb_download_dir = _coalesce_value(
        args.qb_download_dir, qb_module.get("download_dir"), settings.get("qb_download_dir")
    )
    spec.qb_download_dir = Path(str(qb_download_dir)) if qb_download_dir else None
    qb_cli_module, _ = get_search_module(settings, "qbittorrent-cli")
    spec.qb_cli_command = _coalesce_value(
        args.qb_cli_command, qb_cli_module.get("command"), settings.get("qb_cli_command")
    )
    qb_cli_timeout = _coalesce_int(
        args.qb_cli_timeout, qb_cli_module.get("timeout"), settings.get("qb_cli_timeout")
    )
    if qb_cli_timeout:
        spec.qb_cli_timeout = qb_cli_timeout
    spec.allow_torrents = args.allow_torrents
    spec.download_enabled = not args.no_download
    spec.download_search_results = args.download_search_results or bool(terms)
    spec.download_backend = args.download_backend
    spec.download_wait = not args.download_no_wait
    spec.download_seed = bool(args.seed)
    if args.seed_ratio is not None:
        spec.download_seed_ratio = float(args.seed_ratio)
    if args.seed_time_min is not None:
        spec.download_seed_time_min = int(args.seed_time_min)
    if args.upload_kbps is not None:
        spec.download_upload_kbps = int(args.upload_kbps)
    if args.download_max_bytes is not None:
        spec.download_max_bytes = args.download_max_bytes
    spec.download_cache_mode = args.download_cache_mode
    if args.download_cache_dir:
        spec.download_cache_dir = Path(args.download_cache_dir)
    spec.transmission_host = args.transmission_host
    spec.transmission_port = args.transmission_port
    spec.transmission_user = args.transmission_user
    spec.transmission_pass = args.transmission_pass

    pipeline = DataCurationPipeline(spec)
    result = pipeline.run()

    if language == "de":
        print("Fetch fertig.")
    else:
        print("Fetch completed.")
    print(f"- run_id: {pipeline.run_id}")
    print(f"- workspace: {pipeline.workspace}")
    print(f"- search_provider: {provider}")
    print(f"- downloads: {pipeline.stats.get('download')}")
    print(f"- outputs: {pipeline.outputs}")
    if result.get("error"):
        print(f"- error: {result.get('error')}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
