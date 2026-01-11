from __future__ import annotations

import hashlib
import hmac
import json
import os
import platform
import secrets
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import getpass

from chappie_core.settings_store import SETTINGS_PATH, save_settings
from chappie_core.access_guard_ca import AccessGuardCA, CertRequest
from chappie_core.log_router import log_security_event
from chappie_core.module_integrity import ModuleIntegrityManager


def hash_passphrase(passphrase: str, salt: str) -> str:
    payload = (salt + passphrase).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def normalize_access_guard_mode(value: Optional[str]) -> str:
    mode = str(value or "").strip().lower()
    if mode in {"session", "ephemeral", "temp", "temporary"}:
        return "session"
    return "persistent"


def normalize_access_guard_passphrase_mode(value: Optional[str]) -> str:
    mode = str(value or "").strip().lower()
    if mode in {"derived", "auto", "fingerprint"}:
        return "derived"
    return "manual"


def _normalize_hash_algorithm(value: Optional[str]) -> str:
    algo = str(value or "").strip().lower()
    if not algo:
        return "sha256"
    if algo in hashlib.algorithms_available:
        return algo
    return "sha256"


@dataclass
class DerivedPassphrase:
    passphrase: str
    fingerprint_sha256: str
    fingerprint_md5: str
    fingerprint_prev: str
    local_only: bool
    rekey: bool


def _resolve_integrity_paths(settings: Dict[str, Any]) -> Dict[str, Path]:
    modules = settings.get("integrity_modules") or []
    paths: Dict[str, Path] = {}
    for entry in modules:
        if not entry:
            continue
        try:
            path = Path(str(entry))
        except Exception:
            continue
        paths[str(path)] = path
    return paths


def _compute_manifest_fingerprint(
    paths: Dict[str, Path],
    *,
    hash_algorithm: str,
) -> Dict[str, str]:
    manager = ModuleIntegrityManager(hash_algorithm=hash_algorithm)
    entries = []
    for label, path in sorted(paths.items()):
        if not path.exists():
            continue
        try:
            digest = manager.compute_hash(path)
        except Exception:
            continue
        entries.append({"path": label, "hash": digest})
    if entries:
        payload = json.dumps(entries, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    else:
        payload = json.dumps({"empty": True}, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    fingerprint_sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    fingerprint_md5 = hashlib.md5(payload.encode("utf-8")).hexdigest()
    return {"sha256": fingerprint_sha, "md5": fingerprint_md5}


def _apply_local_only_policy(settings: Dict[str, Any], reason: str) -> None:
    policy = dict(settings.get("network_policy") or {})
    policy["allow_localhost"] = True
    policy["allow_private"] = False
    policy["allow_http"] = True
    policy["allow_hosts"] = ["localhost", "127.0.0.1", "::1"]
    policy["deny_hosts"] = []
    settings["network_policy"] = policy
    settings["_access_guard_local_only"] = True
    settings["_access_guard_local_only_reason"] = reason
    log_security_event(
        {
            "event": "access_guard_local_only",
            "reason": reason,
        }
    )


def _derive_access_guard_passphrase(
    settings: Dict[str, Any],
    *,
    guard_mode: str,
) -> DerivedPassphrase:
    file_algo = _normalize_hash_algorithm(settings.get("integrity_hash_algo"))
    passphrase_algo = _normalize_hash_algorithm(settings.get("access_guard_passphrase_algo"))
    paths = _resolve_integrity_paths(settings)
    fingerprints = _compute_manifest_fingerprint(paths, hash_algorithm=file_algo)
    fingerprint_sha = fingerprints["sha256"]
    fingerprint_md5 = fingerprints["md5"]
    stored = str(settings.get("access_guard_fingerprint_sha256") or "")
    fingerprint_prev = stored if stored and stored != fingerprint_sha else ""
    allow_rekey = bool(settings.get("access_guard_allow_rekey"))
    if os.environ.get("CHAPPIE_ACCESS_REKEY") == "1":
        allow_rekey = True
    local_only = False
    rekey = False
    if stored and stored != fingerprint_sha:
        if allow_rekey:
            rekey = True
            settings["access_guard_fingerprint_prev"] = stored
            settings["access_guard_fingerprint_sha256"] = fingerprint_sha
            settings["access_guard_fingerprint_md5"] = fingerprint_md5
        else:
            local_only = True
            settings["_access_guard_fingerprint_pending"] = fingerprint_sha
        log_security_event(
            {
                "event": "access_guard_fingerprint_changed",
                "old": stored,
                "new": fingerprint_sha,
                "local_only": local_only,
                "rekey": rekey,
            }
        )
    elif not stored:
        settings["access_guard_fingerprint_sha256"] = fingerprint_sha
        settings["access_guard_fingerprint_md5"] = fingerprint_md5

    device_id = _ensure_device_id(settings, persist=(guard_mode != "session"))
    ca_epoch = str((settings.get("access_guard_ca") or {}).get("epoch") or "0")
    material = f"{fingerprint_sha}:{device_id}:{ca_epoch}"
    key = str(settings.get("access_guard_passphrase_key") or "")
    if key:
        derived = hmac.new(
            key.encode("utf-8"),
            material.encode("utf-8"),
            digestmod=passphrase_algo,
        ).hexdigest()
    else:
        derived = hashlib.new(passphrase_algo, material.encode("utf-8")).hexdigest()
    return DerivedPassphrase(
        passphrase=derived,
        fingerprint_sha256=fingerprint_sha,
        fingerprint_md5=fingerprint_md5,
        fingerprint_prev=fingerprint_prev,
        local_only=local_only,
        rekey=rekey,
    )


def ensure_access_guard(
    *,
    settings: Dict[str, Any],
    internet_enabled: bool,
    set_passphrase: bool = False,
    passphrase: Optional[str] = None,
    allow_prompt: bool = True,
    mode: Optional[str] = None,
) -> None:
    if not bool(settings.get("access_guard_enabled", True)):
        return
    if not internet_enabled:
        return

    guard_mode = normalize_access_guard_mode(mode or settings.get("access_guard_mode"))
    passphrase_mode = normalize_access_guard_passphrase_mode(
        settings.get("access_guard_passphrase_mode")
    )
    if passphrase_mode == "derived":
        derived = _derive_access_guard_passphrase(settings, guard_mode=guard_mode)
        effective_mode = guard_mode
        if derived.local_only:
            _apply_local_only_policy(settings, reason="fingerprint_mismatch")
            if guard_mode != "session":
                effective_mode = "session"
            existing = os.environ.get("CHAPPIE_ACCESS_CERT")
            if existing:
                AccessGuardCA(settings=settings).revoke(existing, "fingerprint_mismatch")
        if effective_mode == "session":
            session_ready = bool(
                settings.get("_access_guard_session_salt")
                and settings.get("_access_guard_session_hash")
            )
            _ensure_access_guard_session(
                settings=settings,
                set_passphrase=not session_ready,
                passphrase=derived.passphrase,
                allow_prompt=False,
            )
        else:
            salt = str(settings.get("access_guard_salt") or "")
            if not salt:
                salt = secrets.token_hex(16)
            settings["access_guard_salt"] = salt
            settings["access_guard_hash"] = hash_passphrase(derived.passphrase, salt)
            save_settings(settings, SETTINGS_PATH)
        metadata = {
            "passphrase_mode": "derived",
            "fingerprint_sha256": derived.fingerprint_sha256,
            "fingerprint_md5": derived.fingerprint_md5,
            "fingerprint_prev": derived.fingerprint_prev,
            "rekey": derived.rekey,
            "local_only": derived.local_only,
        }
        _maybe_issue_access_guard_cert(settings, effective_mode, metadata=metadata)
        return
    if guard_mode == "session":
        _ensure_access_guard_session(
            settings=settings,
            set_passphrase=set_passphrase,
            passphrase=passphrase,
            allow_prompt=allow_prompt,
        )
        _maybe_issue_access_guard_cert(settings, guard_mode, metadata=None)
        return

    salt = str(settings.get("access_guard_salt") or "")
    stored = str(settings.get("access_guard_hash") or "")
    env_pass = os.environ.get("CHAPPIE_ACCESS_PASS")

    def prompt_new_passphrase() -> str:
        if not allow_prompt or not sys.stdin.isatty():
            raise RuntimeError("Access guard requires a TTY to set a passphrase.")
        first = getpass.getpass("Set access passphrase: ").strip()
        second = getpass.getpass("Confirm passphrase: ").strip()
        if not first:
            raise RuntimeError("Access guard: empty passphrase.")
        if first != second:
            raise RuntimeError("Access guard: passphrases do not match.")
        return first

    def prompt_passphrase() -> str:
        if not allow_prompt or not sys.stdin.isatty():
            raise RuntimeError(
                "Access guard requires a passphrase. Provide --access-pass or CHAPPIE_ACCESS_PASS."
            )
        return getpass.getpass("Access passphrase: ").strip()

    if set_passphrase:
        chosen = passphrase or env_pass or prompt_new_passphrase()
        if not salt:
            salt = secrets.token_hex(16)
        settings["access_guard_salt"] = salt
        settings["access_guard_hash"] = hash_passphrase(chosen, salt)
        save_settings(settings, SETTINGS_PATH)
        print("[Access Guard] Passphrase stored.")
        _maybe_issue_access_guard_cert(settings, guard_mode, metadata=None)
        return

    if not salt or not stored:
        chosen = passphrase or env_pass or prompt_new_passphrase()
        if not salt:
            salt = secrets.token_hex(16)
        settings["access_guard_salt"] = salt
        settings["access_guard_hash"] = hash_passphrase(chosen, salt)
        save_settings(settings, SETTINGS_PATH)
        print("[Access Guard] Passphrase initialized.")
        _maybe_issue_access_guard_cert(settings, guard_mode, metadata=None)
        return

    chosen = passphrase or env_pass or prompt_passphrase()
    if not chosen:
        raise RuntimeError("Access guard: empty passphrase.")
    if hash_passphrase(chosen, salt) != stored:
        raise RuntimeError("Access guard: invalid passphrase.")
    _maybe_issue_access_guard_cert(settings, guard_mode, metadata=None)


def _ensure_access_guard_session(
    *,
    settings: Dict[str, Any],
    set_passphrase: bool,
    passphrase: Optional[str],
    allow_prompt: bool,
) -> None:
    session_salt = str(settings.get("_access_guard_session_salt") or "")
    session_hash = str(settings.get("_access_guard_session_hash") or "")
    env_pass = os.environ.get("CHAPPIE_ACCESS_PASS")

    def prompt_new_passphrase() -> str:
        if not allow_prompt or not sys.stdin.isatty():
            raise RuntimeError("Access guard requires a TTY to set a passphrase.")
        first = getpass.getpass("Set access passphrase (session): ").strip()
        second = getpass.getpass("Confirm passphrase: ").strip()
        if not first:
            raise RuntimeError("Access guard: empty passphrase.")
        if first != second:
            raise RuntimeError("Access guard: passphrases do not match.")
        return first

    def prompt_passphrase() -> str:
        if not allow_prompt or not sys.stdin.isatty():
            raise RuntimeError(
                "Access guard requires a passphrase. Provide --access-pass or CHAPPIE_ACCESS_PASS."
            )
        return getpass.getpass("Access passphrase (session): ").strip()

    session_ready = bool(session_salt and session_hash)
    if set_passphrase or not session_ready:
        chosen = passphrase or env_pass or prompt_new_passphrase()
        if not chosen:
            raise RuntimeError("Access guard: empty passphrase.")
        if not session_salt:
            session_salt = secrets.token_hex(16)
        settings["_access_guard_session_salt"] = session_salt
        settings["_access_guard_session_hash"] = hash_passphrase(chosen, session_salt)
        os.environ["CHAPPIE_ACCESS_PASS"] = chosen
        print("[Access Guard] Session passphrase initialized.")
        return

    if not passphrase and not env_pass:
        return

    chosen = passphrase or env_pass or prompt_passphrase()
    if not chosen:
        raise RuntimeError("Access guard: empty passphrase.")
    if hash_passphrase(chosen, session_salt) != session_hash:
        raise RuntimeError("Access guard: invalid passphrase.")
    os.environ["CHAPPIE_ACCESS_PASS"] = chosen


def _ensure_device_id(settings: Dict[str, Any], *, persist: bool = True) -> str:
    device_id = str(settings.get("device_id", "") or "").strip()
    if device_id:
        return device_id
    hostname = platform.node() or "chappie"
    device_id = f"{hostname}-{uuid.uuid4().hex[:8]}"
    settings["device_id"] = device_id
    if persist:
        save_settings(settings, SETTINGS_PATH)
    return device_id


def ensure_device_id(settings: Dict[str, Any], *, persist: bool = True) -> str:
    return _ensure_device_id(settings, persist=persist)


def _maybe_issue_access_guard_cert(
    settings: Dict[str, Any],
    guard_mode: str,
    *,
    metadata: Optional[Dict[str, Any]],
) -> None:
    ca_config = settings.get("access_guard_ca") or {}
    if not bool(ca_config.get("enabled", True)):
        return
    if guard_mode == "session" and not os.environ.get("CHAPPIE_ACCESS_PASS"):
        return

    existing = os.environ.get("CHAPPIE_ACCESS_CERT")
    ca = AccessGuardCA(settings=settings)
    if existing:
        cert, reason = ca.verify(existing)
        if cert and not reason:
            return

    device_id = _ensure_device_id(settings, persist=(guard_mode != "session"))
    role = "session" if guard_mode == "session" else "service"
    ttl_config = ca_config.get("role_ttl_seconds") or {}
    ttl = int(ttl_config.get(role, ca_config.get("max_ttl_seconds", 3600)) or 3600)
    scopes = ca_config.get("default_scopes") or ["network.*"]
    network_policy = settings.get("network_policy") or {}
    local_only = bool(settings.get("_access_guard_local_only"))
    if local_only:
        allowed_hosts = ["localhost", "127.0.0.1", "::1"]
    else:
        allowed_hosts = list(network_policy.get("allow_hosts") or [])
    allowed_ports = list(network_policy.get("allow_ports") or [])
    request = CertRequest(
        subject_id=device_id,
        role=role,
        scopes=list(scopes),
        ttl_seconds=ttl,
        purpose=f"access_guard_{guard_mode}",
        allowed_hosts=allowed_hosts,
        allowed_ports=[int(port) for port in allowed_ports if str(port).isdigit()],
        metadata=metadata or {},
        caller_fingerprint=(metadata or {}).get("fingerprint_md5"),
    )
    cert, reason = ca.issue(request)
    if cert and not reason:
        os.environ["CHAPPIE_ACCESS_CERT"] = cert.cert_id
