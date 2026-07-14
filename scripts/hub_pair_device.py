#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.access_guard import ensure_device_id
from chappie_core.access_guard_ca import AccessGuardCA, CertRecord, CertRequest
from chappie_core.settings_store import SETTINGS_PATH, load_settings, save_settings


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pair a device with the Chappie hub")
    parser.add_argument(
        "--action",
        choices=["request", "approve", "import"],
        required=True,
        help="Pairing action (request/approve/import)",
    )
    parser.add_argument("--request", help="Path to a pairing request (approve)")
    parser.add_argument("--cert", help="Path to a pairing cert bundle (import)")
    parser.add_argument("--output", help="Output path for request/cert bundle")
    parser.add_argument("--device-id", help="Override device id for request")
    parser.add_argument("--label", help="Human label for the device")
    parser.add_argument("--role", default="device", help="Role for the issued cert (default: device)")
    parser.add_argument("--scope", action="append", help="Scope for the cert (repeatable)")
    parser.add_argument("--ttl-seconds", type=int, help="TTL in seconds for the cert")
    parser.add_argument("--purpose", help="Purpose string for the cert")
    parser.add_argument("--allow-host", action="append", help="Allowed host (repeatable)")
    parser.add_argument("--allow-port", action="append", help="Allowed port (repeatable)")
    parser.add_argument("--hub-host", help="Hub host to lock into the cert")
    parser.add_argument("--hub-port", type=int, help="Hub port to lock into the cert")
    parser.add_argument("--lock-to-hub", action="store_true", default=None, help="Lock cert to hub host")
    parser.add_argument(
        "--no-lock-to-hub",
        action="store_false",
        dest="lock_to_hub",
        help="Do not lock cert to hub host",
    )
    parser.add_argument("--trust-score", type=float, help="Set trust score before issuing")
    parser.add_argument("--trust-delta", type=float, help="Adjust trust score before issuing")
    parser.add_argument(
        "--apply-host",
        action="store_true",
        help="On import, set hub_client_host from cert allowed_hosts",
    )
    parser.add_argument(
        "--apply-port",
        action="store_true",
        help="On import, set hub_client_port from cert allowed_ports",
    )
    parser.add_argument(
        "--import-ca",
        action="store_true",
        help="On import, append the cert record into local access_guard cert store",
    )
    parser.add_argument(
        "--no-persist-device-id",
        action="store_true",
        help="Do not persist device id when generating requests",
    )
    return parser.parse_args()


def _resolve_default_ttl(settings: Dict[str, Any], role: str) -> int:
    ca_config = settings.get("access_guard_ca") or {}
    role_ttls = ca_config.get("role_ttl_seconds") or {}
    return int(role_ttls.get(role, ca_config.get("max_ttl_seconds", 3600)) or 3600)


def _resolve_default_scopes(settings: Dict[str, Any]) -> List[str]:
    return ["hub.*", "pipeline.*"]


def _collect_ports(entries: Optional[List[str]]) -> List[int]:
    ports: List[int] = []
    for entry in entries or []:
        try:
            ports.append(int(entry))
        except (TypeError, ValueError):
            continue
    return ports


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")


def _request_path(root: Path, device_id: str) -> Path:
    return root / "storage" / "hub" / "pair_requests" / f"{device_id}_request.json"


def _cert_path(root: Path, device_id: str, cert_id: str) -> Path:
    return root / "storage" / "hub" / "pair_certs" / f"{device_id}_{cert_id}.json"


def _handle_request(args: argparse.Namespace) -> int:
    settings = load_settings(SETTINGS_PATH)
    device_id = args.device_id or ensure_device_id(
        settings, persist=not args.no_persist_device_id
    )

    scopes = args.scope or _resolve_default_scopes(settings)
    ttl = args.ttl_seconds if args.ttl_seconds is not None else _resolve_default_ttl(settings, args.role)
    purpose = args.purpose or "hub_pair_request"

    allowed_hosts = [str(item) for item in (args.allow_host or []) if str(item).strip()]
    allowed_ports = _collect_ports(args.allow_port)

    hub_host = (
        args.hub_host
        or str(settings.get("hub_client_host") or settings.get("hub_host") or "")
    ).strip()
    hub_port = args.hub_port or int(settings.get("hub_client_port") or settings.get("hub_port") or 0)
    lock_to_hub = args.lock_to_hub
    if lock_to_hub is None:
        lock_to_hub = bool(hub_host)
    if lock_to_hub:
        if not hub_host:
            print("Missing hub host for --lock-to-hub.")
            return 2
        if hub_host not in allowed_hosts:
            allowed_hosts.append(hub_host)
        if hub_port and hub_port not in allowed_ports:
            allowed_ports.append(int(hub_port))

    request: Dict[str, Any] = {
        "request_id": uuid.uuid4().hex[:12],
        "requested_at": _now_iso(),
        "subject_id": device_id,
        "role": args.role,
        "scopes": list(scopes),
        "ttl_seconds": int(ttl),
        "purpose": purpose,
        "allowed_hosts": allowed_hosts,
        "allowed_ports": allowed_ports,
        "metadata": {
            "label": args.label or "",
            "hostname": platform.node(),
            "platform": platform.platform(),
        },
    }

    output = Path(args.output) if args.output else _request_path(ROOT, device_id)
    _write_json(output, request)
    print(f"[HubPair] Request saved: {output}")
    return 0


def _handle_approve(args: argparse.Namespace) -> int:
    if not args.request:
        print("Missing --request for approve.")
        return 2
    request_path = Path(args.request)
    if not request_path.exists():
        print(f"Request not found: {request_path}")
        return 2
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"Failed to read request: {exc}")
        return 2

    settings = load_settings(SETTINGS_PATH)
    ca = AccessGuardCA(settings=settings)
    subject_id = str(request.get("subject_id") or "").strip()
    if not subject_id:
        print("Invalid request: subject_id missing.")
        return 2

    if args.trust_score is not None and args.trust_delta is not None:
        print("--trust-score and --trust-delta are mutually exclusive.")
        return 2
    if args.trust_score is not None:
        ca.set_trust_score(subject_id, float(args.trust_score))
    elif args.trust_delta is not None:
        ca.adjust_trust_score(subject_id, float(args.trust_delta))

    cert, reason = ca.issue(
        CertRequest(
            subject_id=subject_id,
            role=str(request.get("role") or "device"),
            scopes=list(request.get("scopes") or _resolve_default_scopes(settings)),
            ttl_seconds=int(request.get("ttl_seconds") or _resolve_default_ttl(settings, "device")),
            purpose=str(request.get("purpose") or "hub_pair_issue"),
            allowed_hosts=list(request.get("allowed_hosts") or []),
            allowed_ports=list(request.get("allowed_ports") or []),
            metadata=dict(request.get("metadata") or {}),
        )
    )
    if not cert:
        print(f"Cert issuance failed: {reason}")
        return 2

    bundle = {
        "issued_at": _now_iso(),
        "cert": cert.__dict__,
        "request": request,
    }
    output = Path(args.output) if args.output else _cert_path(ROOT, subject_id, cert.cert_id)
    _write_json(output, bundle)
    print(f"[HubPair] Cert issued: {cert.cert_id}")
    print(f"[HubPair] Cert bundle saved: {output}")
    return 0


def _handle_import(args: argparse.Namespace) -> int:
    if not args.cert:
        print("Missing --cert for import.")
        return 2
    cert_path = Path(args.cert)
    if not cert_path.exists():
        print(f"Cert bundle not found: {cert_path}")
        return 2
    try:
        bundle = json.loads(cert_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"Failed to read cert bundle: {exc}")
        return 2

    cert_payload = bundle.get("cert") or {}
    cert_id = str(cert_payload.get("cert_id") or bundle.get("cert_id") or "").strip()
    if not cert_id:
        print("Invalid cert bundle: cert_id missing.")
        return 2

    settings = load_settings(SETTINGS_PATH)
    settings["hub_client_cert"] = cert_id
    if args.apply_host:
        allowed_hosts = cert_payload.get("allowed_hosts") or []
        if allowed_hosts:
            settings["hub_client_host"] = str(allowed_hosts[0])
    if args.apply_port:
        allowed_ports = cert_payload.get("allowed_ports") or []
        if allowed_ports:
            settings["hub_client_port"] = int(allowed_ports[0])
    save_settings(settings, SETTINGS_PATH)

    if args.import_ca and cert_payload:
        try:
            record = CertRecord(**cert_payload)
        except TypeError as exc:
            print(f"Invalid cert record: {exc}")
            return 2
        ca = AccessGuardCA(settings=settings)
        ca.cert_store.append(record)
        print("[HubPair] Cert record appended to local access_guard store.")

    print(f"[HubPair] hub_client_cert set to {cert_id}")
    return 0


def main() -> int:
    args = parse_args()
    if args.action == "request":
        return _handle_request(args)
    if args.action == "approve":
        return _handle_approve(args)
    if args.action == "import":
        return _handle_import(args)
    print(f"Unsupported action: {args.action}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
