from __future__ import annotations

import fnmatch
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from chappie_core.log_router import log_security_event


DEFAULT_BASE = Path("storage") / "access_guard"
DEFAULT_CERTS = DEFAULT_BASE / "certs.jsonl"
DEFAULT_REVOKED = DEFAULT_BASE / "revoked.jsonl"
DEFAULT_TRUST = DEFAULT_BASE / "trust_scores.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _expires_at(ttl_seconds: int) -> str:
    return datetime.fromtimestamp(time.time() + ttl_seconds, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


@dataclass
class CertRequest:
    subject_id: str
    role: str
    scopes: List[str]
    ttl_seconds: int
    purpose: str
    run_id: Optional[str] = None
    step: Optional[str] = None
    allowed_hosts: List[str] = field(default_factory=list)
    allowed_ports: List[int] = field(default_factory=list)
    caller_fingerprint: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CertRecord:
    cert_id: str
    subject_id: str
    role: str
    scopes: List[str]
    issued_at: str
    expires_at: str
    purpose: str
    run_id: Optional[str] = None
    step: Optional[str] = None
    allowed_hosts: List[str] = field(default_factory=list)
    allowed_ports: List[int] = field(default_factory=list)
    status: str = "active"
    trust_score: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PolicyDecision:
    allowed: bool
    reason: str


class TrustStore:
    def __init__(self, path: Path = DEFAULT_TRUST) -> None:
        self.path = path

    def load(self) -> Dict[str, float]:
        if not self.path.exists():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        if not isinstance(payload, dict):
            return {}
        return {str(key): float(value) for key, value in payload.items()}

    def save(self, scores: Dict[str, float]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(scores, ensure_ascii=True, indent=2), encoding="utf-8")

    def get(self, subject_id: str, default: float) -> float:
        return self.load().get(subject_id, default)

    def update(self, subject_id: str, delta: float, *, floor: float = 0.0, ceil: float = 1.0) -> float:
        scores = self.load()
        current = float(scores.get(subject_id, 1.0))
        updated = max(floor, min(ceil, current + delta))
        scores[subject_id] = updated
        self.save(scores)
        return updated

    def set(self, subject_id: str, score: float, *, floor: float = 0.0, ceil: float = 1.0) -> float:
        scores = self.load()
        updated = max(floor, min(ceil, float(score)))
        scores[subject_id] = updated
        self.save(scores)
        return updated


class CertStore:
    def __init__(self, path: Path = DEFAULT_CERTS) -> None:
        self.path = path

    def append(self, record: CertRecord) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record.__dict__, ensure_ascii=True) + "\n")

    def load_latest(self, cert_id: str) -> Optional[CertRecord]:
        if not self.path.exists():
            return None
        latest: Optional[Dict[str, Any]] = None
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    payload = json.loads(line)
                except Exception:
                    continue
                if payload.get("cert_id") == cert_id:
                    latest = payload
        if not latest:
            return None
        return CertRecord(**latest)


class RevocationStore:
    def __init__(self, path: Path = DEFAULT_REVOKED) -> None:
        self.path = path

    def revoke(self, cert_id: str, reason: str, context: Optional[Dict[str, Any]] = None) -> None:
        payload = {
            "timestamp": _now_iso(),
            "cert_id": cert_id,
            "reason": reason,
            "context": context or {},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=True) + "\n")

    def is_revoked(self, cert_id: str) -> bool:
        if not self.path.exists():
            return False
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    payload = json.loads(line)
                except Exception:
                    continue
                if payload.get("cert_id") == cert_id:
                    return True
        return False


class PolicyEngine:
    def __init__(self, policy: Optional[Dict[str, Any]] = None) -> None:
        self.policy = policy or {}

    def evaluate_request(self, request: CertRequest, trust_score: float) -> PolicyDecision:
        min_score = float(self.policy.get("trust_min_issue", 0.4))
        if trust_score < min_score:
            return PolicyDecision(False, "trust_score_too_low")
        allowed_roles = self.policy.get("allowed_roles") or []
        if allowed_roles and request.role not in allowed_roles:
            return PolicyDecision(False, "role_not_allowed")
        if not request.scopes:
            return PolicyDecision(False, "missing_scopes")
        max_ttl = int(self.policy.get("max_ttl_seconds", 86400))
        role_ttls = self.policy.get("role_ttl_seconds") or {}
        limit = int(role_ttls.get(request.role, max_ttl))
        if request.ttl_seconds <= 0:
            return PolicyDecision(False, "invalid_ttl")
        if request.ttl_seconds > limit:
            return PolicyDecision(False, "ttl_too_long")
        return PolicyDecision(True, "ok")

    def evaluate_usage(self, cert: CertRecord, context: Dict[str, Any]) -> PolicyDecision:
        action = str(context.get("action") or context.get("scope") or "")
        if action and not _scope_allowed(action, cert.scopes):
            return PolicyDecision(False, "scope_violation")
        host = str(context.get("host") or "").lower()
        if host and cert.allowed_hosts:
            if not any(fnmatch.fnmatch(host, pattern.lower()) for pattern in cert.allowed_hosts):
                return PolicyDecision(False, "host_violation")
        port = context.get("port")
        if port is not None and cert.allowed_ports:
            try:
                port_val = int(port)
            except (TypeError, ValueError):
                return PolicyDecision(False, "invalid_port")
            if port_val not in cert.allowed_ports:
                return PolicyDecision(False, "port_violation")
        return PolicyDecision(True, "ok")


class AccessGuardCA:
    def __init__(
        self,
        *,
        settings: Optional[Dict[str, Any]] = None,
        cert_store: Optional[CertStore] = None,
        trust_store: Optional[TrustStore] = None,
        revocation_store: Optional[RevocationStore] = None,
        policy_engine: Optional[PolicyEngine] = None,
    ) -> None:
        policy = (settings or {}).get("access_guard_ca") or {}
        self.cert_store = cert_store or CertStore()
        self.trust_store = trust_store or TrustStore()
        self.revocation_store = revocation_store or RevocationStore()
        self.policy_engine = policy_engine or PolicyEngine(policy)
        self.trust_default = float(policy.get("trust_default", 1.0))
        self.trust_reward = float(policy.get("trust_reward", 0.01))
        self.trust_penalty = float(policy.get("trust_penalty", -0.1))
        self.revocation_on_violation = bool(policy.get("revocation_on_violation", True))

    def issue(self, request: CertRequest) -> Tuple[Optional[CertRecord], Optional[str]]:
        trust_score = self.trust_store.get(request.subject_id, self.trust_default)
        decision = self.policy_engine.evaluate_request(request, trust_score)
        if not decision.allowed:
            log_security_event(
                {
                    "event": "cert_denied",
                    "subject_id": request.subject_id,
                    "role": request.role,
                    "reason": decision.reason,
                }
            )
            return None, decision.reason
        metadata = dict(request.metadata or {})
        if request.caller_fingerprint:
            metadata.setdefault("caller_fingerprint", request.caller_fingerprint)
        cert = CertRecord(
            cert_id=str(uuid.uuid4()),
            subject_id=request.subject_id,
            role=request.role,
            scopes=list(request.scopes),
            issued_at=_now_iso(),
            expires_at=_expires_at(request.ttl_seconds),
            purpose=request.purpose,
            run_id=request.run_id,
            step=request.step,
            allowed_hosts=list(request.allowed_hosts),
            allowed_ports=list(request.allowed_ports),
            trust_score=trust_score,
            metadata=metadata,
        )
        self.cert_store.append(cert)
        log_security_event(
            {
                "event": "cert_issued",
                "cert_id": cert.cert_id,
                "subject_id": cert.subject_id,
                "role": cert.role,
                "expires_at": cert.expires_at,
                "fingerprint": metadata.get("fingerprint_sha256"),
                "fingerprint_prev": metadata.get("fingerprint_prev"),
            }
        )
        return cert, None

    def verify(self, cert_id: str) -> Tuple[Optional[CertRecord], Optional[str]]:
        cert = self.cert_store.load_latest(cert_id)
        if not cert:
            return None, "cert_not_found"
        if cert.status != "active":
            return None, "cert_not_active"
        if self.revocation_store.is_revoked(cert_id):
            return None, "cert_revoked"
        if _is_expired(cert.expires_at):
            return None, "cert_expired"
        return cert, None

    def record_usage(self, cert_id: str, context: Dict[str, Any]) -> PolicyDecision:
        cert, reason = self.verify(cert_id)
        if not cert:
            return PolicyDecision(False, reason or "invalid_cert")
        if context.get("allowed") is False:
            decision = PolicyDecision(False, "policy_block")
            log_security_event(
                {
                    "event": "cert_violation",
                    "cert_id": cert_id,
                    "subject_id": cert.subject_id,
                    "reason": decision.reason,
                    "context": context,
                }
            )
            self.trust_store.update(cert.subject_id, self.trust_penalty)
            if self.revocation_on_violation:
                self.revoke(cert_id, decision.reason, context=context)
            return decision
        decision = self.policy_engine.evaluate_usage(cert, context)
        if not decision.allowed:
            log_security_event(
                {
                    "event": "cert_violation",
                    "cert_id": cert_id,
                    "subject_id": cert.subject_id,
                    "reason": decision.reason,
                    "context": context,
                }
            )
            self.trust_store.update(cert.subject_id, self.trust_penalty)
            if self.revocation_on_violation:
                self.revoke(cert_id, decision.reason, context=context)
        else:
            self.trust_store.update(cert.subject_id, self.trust_reward)
        return decision

    def revoke(self, cert_id: str, reason: str, *, context: Optional[Dict[str, Any]] = None) -> None:
        self.revocation_store.revoke(cert_id, reason, context=context)
        log_security_event(
            {
                "event": "cert_revoked",
                "cert_id": cert_id,
                "reason": reason,
                "context": context or {},
            }
        )

    def set_trust_score(
        self,
        subject_id: str,
        score: float,
        *,
        floor: float = 0.0,
        ceil: float = 1.0,
    ) -> float:
        updated = self.trust_store.set(subject_id, score, floor=floor, ceil=ceil)
        log_security_event(
            {
                "event": "trust_set",
                "subject_id": subject_id,
                "score": updated,
            }
        )
        return updated

    def adjust_trust_score(
        self,
        subject_id: str,
        delta: float,
        *,
        floor: float = 0.0,
        ceil: float = 1.0,
    ) -> float:
        updated = self.trust_store.update(subject_id, delta, floor=floor, ceil=ceil)
        log_security_event(
            {
                "event": "trust_updated",
                "subject_id": subject_id,
                "delta": delta,
                "score": updated,
            }
        )
        return updated


def _scope_allowed(action: str, scopes: Iterable[str]) -> bool:
    action = action.strip().lower()
    for scope in scopes:
        if not scope:
            continue
        if fnmatch.fnmatch(action, scope.lower()):
            return True
    return False


def _is_expired(expires_at: str) -> bool:
    try:
        expiry = datetime.strptime(expires_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except Exception:
        return True
    return datetime.now(timezone.utc) >= expiry


def build_usage_callback(settings: Optional[Dict[str, Any]], cert_id: Optional[str]):
    if not cert_id:
        return None
    ca = AccessGuardCA(settings=settings or {})

    def _callback(context: Dict[str, Any]) -> PolicyDecision:
        # Return the CA decision to NetworkPolicy.  The caller must be able to
        # stop the actual request when a certificate is revoked, expired, or
        # outside its scope; recording the decision as a side effect is not
        # sufficient for a non-autonomous network gate.
        return ca.record_usage(cert_id, context)

    return _callback
