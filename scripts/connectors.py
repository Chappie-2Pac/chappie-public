#!/usr/bin/env python3
"""
Connector runner: list and execute registered connectors.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.access_guard import ensure_access_guard
from chappie_core.access_guard_ca import build_usage_callback
from chappie_core.connectors import REGISTRY, ConnectorBase
from chappie_core.log_router import LogRouter
from chappie_core.network_policy import NetworkPolicy, load_network_policy
from chappie_core.settings_store import load_settings


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Chappie connectors")
    parser.add_argument("--list", action="store_true", help="List available connectors")
    parser.add_argument("--connector", action="append", help="Connector name (repeatable)")
    parser.add_argument(
        "--config",
        default="storage/connectors.json",
        help="Connector config JSON (default: storage/connectors.json)",
    )
    parser.add_argument("--execute", action="store_true", help="Execute connector actions")
    parser.add_argument("--dry-run", action="store_true", help="Force dry-run (default)")
    parser.add_argument("--once", action="store_true", help="Run a single iteration when supported")
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=0,
        help="Max iterations for polling connectors (0 = no limit)",
    )
    parser.add_argument("--access-pass", help="Access guard passphrase")
    parser.add_argument(
        "--access-guard-mode",
        choices=["persistent", "session"],
        help="Access guard mode (persistent/session)",
    )
    return parser.parse_args()


def _load_connector_config(path: str) -> Dict[str, Dict[str, Any]]:
    if not path:
        return {}
    config_path = Path(path)
    if not config_path.exists():
        return {}
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    configs: Dict[str, Dict[str, Any]] = {}
    for key, value in payload.items():
        if isinstance(value, dict):
            configs[str(key).lower()] = value
    return configs


def _load_connector_modules() -> None:
    modules = [
        "chappie_core.connectors.filewatch",
        "chappie_core.connectors.chatlog",
        "chappie_core.connectors.webhook",
        "chappie_core.connectors.web_search",
        "chappie_core.connectors.torrent",
        "chappie_core.connectors.email",
    ]
    for module in modules:
        try:
            __import__(module)
        except Exception:
            continue


def _prepare_network_policy(settings: Dict[str, Any], args: argparse.Namespace) -> NetworkPolicy:
    log_router = LogRouter.from_settings(settings)
    ensure_access_guard(
        settings=settings,
        internet_enabled=True,
        passphrase=args.access_pass,
        mode=args.access_guard_mode,
    )
    cert_id = os.environ.get("CHAPPIE_ACCESS_CERT")
    usage_callback = build_usage_callback(settings, cert_id)
    return load_network_policy(
        settings,
        security_logger=log_router.log_security,
        usage_callback=usage_callback,
    )


def _select_connectors(
    requested: Optional[List[str]],
    config: Dict[str, Dict[str, Any]],
) -> List[str]:
    if requested:
        return [str(item).strip().lower() for item in requested if str(item).strip()]
    if config:
        return sorted(config.keys())
    return [connector.name for connector in REGISTRY.list()]


def main() -> int:
    args = parse_args()
    settings = load_settings()
    _load_connector_modules()
    config = _load_connector_config(args.config)

    if args.list:
        for connector in REGISTRY.list():
            desc = connector.description or "-"
            print(f"{connector.name}: {desc}")
        return 0

    requested = _select_connectors(args.connector, config)
    if not requested:
        print("No connectors selected.")
        return 1

    dry_run = not args.execute or args.dry_run
    results = []
    for name in requested:
        try:
            connector_cls = REGISTRY.get(name)
        except KeyError:
            print(f"Unknown connector: {name}")
            continue
        connector_config = config.get(name, {})
        network_policy = None
        if connector_cls.requires_network and not dry_run:
            network_policy = _prepare_network_policy(settings, args)
        connector = connector_cls(
            settings=settings,
            config=connector_config,
            network_policy=network_policy,
        )
        result = connector.run(
            dry_run=dry_run,
            once=args.once,
            max_iterations=args.max_iterations,
        )
        results.append(result.__dict__)

    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
