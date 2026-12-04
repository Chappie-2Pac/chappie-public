#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.access_guard import ensure_access_guard
from chappie_core.access_guard_ca import build_usage_callback
from chappie_core.hub_client import HubClient, HubClientConfig
from chappie_core.hub_server import _filter_pipeline_args
from chappie_core.log_router import LogRouter
from chappie_core.network_policy import load_network_policy
from chappie_core.settings_store import load_settings


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hub client for multi-device operations")
    parser.add_argument(
        "--action",
        choices=["health", "status", "jobs", "job", "run", "stop"],
        help="Action to execute",
    )
    parser.add_argument("--host", help="Hub host override")
    parser.add_argument("--port", type=int, help="Hub port override")
    parser.add_argument("--scheme", choices=["http", "https"], help="Hub scheme override")
    parser.add_argument("--token", help="Hub API token override")
    parser.add_argument("--cert", help="Access Guard cert override for hub requests")
    parser.add_argument("--timeout", type=float, help="Request timeout in seconds")
    parser.add_argument("--limit", type=int, default=50, help="Jobs list limit (default: 50)")
    parser.add_argument("--job-id", help="Job id for job/stop actions")
    parser.add_argument("--execute", action="store_true", help="Execute pipeline run (default: queue)")
    parser.add_argument("--access-pass", help="Access Guard passphrase for remote pipeline runs")
    parser.add_argument("--access-cert", help="Access Guard cert for remote pipeline runs")
    parser.add_argument(
        "--access-guard-mode",
        choices=["persistent", "session"],
        help="Access guard mode (persistent/session)",
    )
    parser.add_argument(
        "--pipeline-arg",
        action="append",
        help="Pipeline argument (repeatable, alternative to -- <args>)",
    )
    parser.add_argument(
        "pipeline_args",
        nargs=argparse.REMAINDER,
        help="Pipeline args after -- (e.g. -- --pipeline-source data/)",
    )
    return parser.parse_args()


def _resolve_host(value: str | None, fallback: str, env_key: str) -> str:
    env = os.environ.get(env_key, "").strip()
    return (value or env or fallback or "127.0.0.1").strip()


def _resolve_port(value: int | None, fallback: int, env_key: str) -> int:
    env = os.environ.get(env_key, "").strip()
    if value is not None:
        return int(value)
    if env.isdigit():
        return int(env)
    return int(fallback)


def _resolve_text(value: str | None, fallback: str, env_key: str) -> str:
    env = os.environ.get(env_key, "").strip()
    return (value or env or fallback or "").strip()


def _collect_pipeline_args(args: argparse.Namespace) -> List[str]:
    collected: List[str] = []
    if args.pipeline_arg:
        collected.extend([str(item) for item in args.pipeline_arg if str(item)])
    remainder = list(args.pipeline_args or [])
    if remainder and remainder[0] == "--":
        remainder = remainder[1:]
    if remainder:
        collected.extend([str(item) for item in remainder])
    return collected


def main() -> int:
    args = parse_args()
    settings = load_settings()

    host = _resolve_host(
        args.host,
        str(settings.get("hub_client_host") or settings.get("hub_host") or ""),
        "CHAPPIE_HUB_HOST",
    )
    port = _resolve_port(
        args.port,
        int(settings.get("hub_client_port") or settings.get("hub_port") or 8844),
        "CHAPPIE_HUB_PORT",
    )
    scheme = _resolve_text(
        args.scheme,
        str(settings.get("hub_client_scheme") or "http"),
        "CHAPPIE_HUB_SCHEME",
    )
    if scheme not in {"http", "https"}:
        scheme = "http"
    token = _resolve_text(
        args.token,
        str(settings.get("hub_client_token") or settings.get("hub_token") or ""),
        "CHAPPIE_HUB_TOKEN",
    )
    cert = _resolve_text(
        args.cert,
        str(settings.get("hub_client_cert") or os.environ.get("CHAPPIE_ACCESS_CERT", "") or ""),
        "CHAPPIE_HUB_CERT",
    )
    timeout = float(args.timeout or settings.get("hub_client_timeout") or 10.0)

    if not args.action:
        print("Missing --action. Use --action health/status/jobs/job/run/stop.")
        return 2

    log_router = LogRouter.from_settings(settings)
    ensure_access_guard(
        settings=settings,
        internet_enabled=True,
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

    client = HubClient(
        HubClientConfig(
            host=host,
            port=port,
            token=token,
            cert_id=cert,
            scheme=scheme or "http",
            timeout=timeout,
        ),
        policy=policy,
    )

    if args.action == "health":
        response = client.health()
    elif args.action == "status":
        response = client.status()
    elif args.action == "jobs":
        response = client.list_jobs(limit=args.limit)
    elif args.action == "job":
        if not args.job_id:
            print("Missing --job-id for job action.")
            return 2
        response = client.read_job(args.job_id)
    elif args.action == "stop":
        if not args.job_id:
            print("Missing --job-id for stop action.")
            return 2
        response = client.stop_job(args.job_id)
    elif args.action == "run":
        pipeline_args = _collect_pipeline_args(args)
        filtered, errors = _filter_pipeline_args(pipeline_args)
        if errors:
            print(json.dumps({"error": "invalid_args", "details": errors}, indent=2))
            return 2
        response = client.run_pipeline(
            filtered,
            execute=args.execute,
            access_pass=args.access_pass,
            access_cert=args.access_cert,
        )
    else:
        print(f"Unsupported action: {args.action}")
        return 2

    payload = {"status": response.status, "payload": response.payload}
    if response.error:
        payload["error"] = response.error
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if response.status and response.status < 400:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
