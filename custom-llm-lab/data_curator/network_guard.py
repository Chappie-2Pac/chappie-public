from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.access_guard import ensure_access_guard
from chappie_core.access_guard_ca import build_usage_callback
from chappie_core.log_router import LogRouter
from chappie_core.network_policy import load_network_policy
from chappie_core.settings_store import load_settings


def guard_url(url: str, *, context: str, action: str = "network.request") -> str:
    settings = load_settings()
    log_router = LogRouter.from_settings(settings)
    ensure_access_guard(
        settings=settings,
        internet_enabled=True,
        allow_prompt=sys.stdin.isatty(),
    )
    cert_id = os.environ.get("CHAPPIE_ACCESS_CERT")
    usage_callback = build_usage_callback(settings, cert_id)
    policy = load_network_policy(
        settings,
        security_logger=log_router.log_security,
        usage_callback=usage_callback,
    )
    safe_url, reason = policy.check_url(url, context=context, action=action)
    if not safe_url:
        raise RuntimeError(f"Network policy blocked {context}: {reason}")
    return safe_url
