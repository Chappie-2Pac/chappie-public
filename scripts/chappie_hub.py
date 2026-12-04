#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.hub_server import run_hub_server
from chappie_core.settings_store import SETTINGS_PATH, load_settings


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chappie Hub Server")
    parser.add_argument(
        "--hub-host",
        help="Hub bind host (default: settings hub_host)",
    )
    parser.add_argument(
        "--hub-port",
        type=int,
        help="Hub bind port (default: settings hub_port)",
    )
    parser.add_argument(
        "--hub-token",
        help="Hub auth token override (default: settings hub_token)",
    )
    parser.add_argument(
        "--hub-allow-remote",
        action="store_true",
        help="Allow non-localhost bind",
    )
    parser.add_argument(
        "--hub-require-access-guard",
        action="store_true",
        help="Require Access Guard certificates",
    )
    parser.add_argument(
        "--hub-no-access-guard",
        action="store_true",
        help="Disable Access Guard requirement",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = load_settings(SETTINGS_PATH)
    require_access_guard = None
    if args.hub_require_access_guard:
        require_access_guard = True
    if args.hub_no_access_guard:
        require_access_guard = False
    run_hub_server(
        settings=settings,
        host=args.hub_host,
        port=args.hub_port,
        token=args.hub_token,
        allow_remote=args.hub_allow_remote,
        require_access_guard=require_access_guard,
    )


if __name__ == "__main__":
    main()
