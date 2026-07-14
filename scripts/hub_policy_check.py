#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.settings_store import SETTINGS_PATH, load_settings


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _check_bind(host: str, port: int) -> Dict[str, object]:
    result: Dict[str, object] = {"ok": False, "error": None}
    try:
        sock = socket.socket()
        sock.bind((host, port))
        sock.close()
        result["ok"] = True
    except OSError as exc:
        result["error"] = str(exc)
    return result


def _check_port_in_use(port: int) -> Optional[str]:
    for tool in ("ss", "netstat"):
        if not shutil.which(tool):
            continue
        if tool == "ss":
            cmd = ["ss", "-lntp"]
        else:
            cmd = ["netstat", "-lntp"]
        try:
            result = subprocess.run(cmd, check=False, capture_output=True, text=True)
        except Exception:
            continue
        text = (result.stdout or "") + (result.stderr or "")
        if f":{port} " in text or f":{port}\n" in text:
            return text.strip()
    return None


def _check_firewall() -> Dict[str, object]:
    checks: Dict[str, object] = {}
    if shutil.which("systemctl"):
        for service in ("nftables", "ufw", "firewalld"):
            try:
                result = subprocess.run(
                    ["systemctl", "is-active", service],
                    check=False,
                    capture_output=True,
                    text=True,
                )
            except Exception:
                continue
            state = (result.stdout or "").strip() or (result.stderr or "").strip()
            if state:
                checks[service] = state
    if shutil.which("ufw"):
        try:
            result = subprocess.run(
                ["ufw", "status"],
                check=False,
                capture_output=True,
                text=True,
            )
            output = (result.stdout or "").strip()
            if output:
                checks["ufw_status"] = output.splitlines()[0]
        except Exception:
            pass
    if shutil.which("firewall-cmd"):
        try:
            result = subprocess.run(
                ["firewall-cmd", "--state"],
                check=False,
                capture_output=True,
                text=True,
            )
            output = (result.stdout or "").strip()
            if output:
                checks["firewalld_state"] = output
        except Exception:
            pass
    return checks


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hub policy check (socket + firewall hints)")
    parser.add_argument("--host", help="Host to bind (default from settings hub_host)")
    parser.add_argument("--port", type=int, help="Port to bind (default from settings hub_port)")
    parser.add_argument("--output", help="Write JSON report to path")
    parser.add_argument("--print", action="store_true", help="Print report JSON")
    return parser.parse_args()


def main() -> int:
    settings = load_settings(SETTINGS_PATH)
    args = parse_args()

    host = args.host or settings.get("hub_host") or "127.0.0.1"
    port = int(args.port or settings.get("hub_port") or 8844)

    report: Dict[str, object] = {
        "timestamp": _now_iso(),
        "host": host,
        "port": port,
        "bind_check": _check_bind(host, port),
        "port_in_use": _check_port_in_use(port),
        "firewall": _check_firewall(),
    }

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")

    if args.print or not args.output:
        print(json.dumps(report, ensure_ascii=True, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
