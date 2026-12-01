from __future__ import annotations

import fnmatch
import ipaddress
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from chappie_core.log_router import log_security_event


NETWORK_POLICY_PROFILES: Dict[str, Dict[str, Any]] = {
    "custom": {},
    "default": {},
    "locked": {
        "allow_http": False,
        "allow_https": False,
        "allow_ftp": False,
        "allow_gopher": False,
        "allow_localhost": False,
        "allow_private": False,
        "allow_hosts": [],
        "deny_hosts": [],
        "allow_ports": [],
        "deny_ports": [],
    },
    "open-web": {
        "allow_http": False,
        "allow_https": True,
        "allow_ftp": False,
        "allow_gopher": False,
        "allow_localhost": True,
        "allow_private": False,
        "allow_hosts": [],
        "deny_hosts": [],
        "allow_ports": [],
        "deny_ports": [],
    },
    "local-only": {
        "allow_http": True,
        "allow_https": True,
        "allow_ftp": False,
        "allow_gopher": False,
        "allow_localhost": True,
        "allow_private": False,
        "allow_hosts": ["localhost", "127.0.0.1", "::1"],
        "deny_hosts": [],
        "allow_ports": [],
        "deny_ports": [],
    },
}

PROFILE_OVERRIDE_KEYS = {
    "allow_hosts",
    "deny_hosts",
    "allow_ports",
    "deny_ports",
    "max_url_length",
    "log_blocked",
    "log_allowed",
}

# These names are commonly used to turn an attacker-controlled hostname into a
# loopback/private address.  We deliberately check them lexically: policy
# evaluation must not perform DNS lookups (and therefore must not create a
# network side effect just to decide whether a network side effect is allowed).
LOCAL_DNS_SUFFIXES = {
    "localtest.me",
    "lvh.me",
    "vcap.me",
    "local.gd",
}
DNS_WILDCARD_SUFFIXES = {"nip.io", "sslip.io", "xip.io"}


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Prevent a request from reaching an unvalidated redirect target.

    A caller may explicitly inspect a ``Location`` header, run it through the
    same policy, and issue a new guarded request.  Following redirects inside
    urllib before that check would make the first request an SSRF bypass.
    """

    def redirect_request(self, *args: Any, **kwargs: Any):
        return None


def build_network_opener(*handlers: urllib.request.BaseHandler) -> urllib.request.OpenerDirector:
    """Build an urllib opener that never follows HTTP redirects."""

    return urllib.request.build_opener(_NoRedirectHandler(), *handlers)


def open_network_url(
    request: urllib.request.Request | str,
    *,
    timeout: Optional[float] = None,
    opener: Optional[urllib.request.OpenerDirector] = None,
):
    """Open a previously policy-checked URL without implicit redirects.

    Policy validation remains the caller's responsibility because the caller
    owns the action/context and must call ``NetworkPolicy.check_url`` first.
    This helper only closes urllib's implicit redirect gap consistently.
    """

    active_opener = opener or build_network_opener()
    if timeout is None:
        return active_opener.open(request)
    return active_opener.open(request, timeout=timeout)


def _private_or_special_ip(value: str) -> Optional[Any]:
    """Return a parsed non-public IP, or ``None`` for ordinary host text."""

    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return None
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return ip
    return None


def _parse_legacy_ipv4(value: str) -> Optional[ipaddress.IPv4Address]:
    """Parse the legacy IPv4 spellings accepted by some HTTP clients.

    This is only used for identifying private-address DNS aliases.  It is not
    used to normalize an allowed URL, so public numeric hostnames retain their
    normal hostname handling.
    """

    if not value or ":" in value:
        return None
    parts = value.split(".")
    if not 1 <= len(parts) <= 4 or any(not part for part in parts):
        return None

    numbers: List[int] = []
    for part in parts:
        try:
            lowered = part.lower()
            if lowered.startswith("0x"):
                number = int(lowered[2:], 16)
            elif len(part) > 1 and part.startswith("0"):
                number = int(part, 8)
            else:
                number = int(part, 10)
        except (TypeError, ValueError):
            return None
        if number < 0:
            return None
        numbers.append(number)

    limits = {1: (0xFFFFFFFF,), 2: (0xFF, 0xFFFFFF), 3: (0xFF, 0xFF, 0xFFFF), 4: (0xFF,) * 4}
    limit = limits[len(numbers)]
    if any(number > max_value for number, max_value in zip(numbers, limit)):
        return None

    if len(numbers) == 1:
        packed = numbers[0]
    elif len(numbers) == 2:
        packed = (numbers[0] << 24) | numbers[1]
    elif len(numbers) == 3:
        packed = (numbers[0] << 24) | (numbers[1] << 16) | numbers[2]
    else:
        packed = (
            (numbers[0] << 24)
            | (numbers[1] << 16)
            | (numbers[2] << 8)
            | numbers[3]
        )
    return ipaddress.IPv4Address(packed)


def _is_obvious_dns_ssrf_host(host: str) -> bool:
    """Detect deterministic DNS aliases for loopback/private addresses.

    This intentionally does not resolve arbitrary DNS names.  It catches
    wildcard DNS services such as ``127.0.0.1.nip.io`` and common encoded
    IPv4 spellings while keeping policy checks offline and deterministic.
    """

    normalized = host.lower().rstrip(".")
    if not normalized:
        return False
    # Literal IPs are handled by the regular localhost/private policy.  This
    # helper is for hostnames which encode or alias those addresses.
    try:
        ipaddress.ip_address(normalized)
    except ValueError:
        pass
    else:
        return False
    if normalized.endswith(".localhost"):
        return True
    if any(normalized == suffix or normalized.endswith(f".{suffix}") for suffix in LOCAL_DNS_SUFFIXES):
        return True

    labels = normalized.split(".")
    wildcard_prefix_len = 0
    for suffix in DNS_WILDCARD_SUFFIXES:
        suffix_labels = suffix.split(".")
        if normalized == suffix or normalized.endswith(f".{suffix}"):
            wildcard_prefix_len = len(labels) - len(suffix_labels)
            break
    wildcard_dns = wildcard_prefix_len > 0
    # Check every short contiguous label sequence so prefixes such as
    # ``proxy.127.0.0.1.nip.io`` are covered as well.
    for start in range(len(labels)):
        for end in range(start + 1, min(len(labels), start + 4) + 1):
            if end - start == 1:
                single_label_alias = len(labels) == 1 or (
                    wildcard_dns and start == 0 and wildcard_prefix_len == 1
                )
                if not single_label_alias:
                    continue
            candidate = ".".join(labels[start:end])
            parsed = _private_or_special_ip(candidate) or _parse_legacy_ipv4(candidate)
            if parsed is not None and _private_or_special_ip(str(parsed)) is not None:
                return True
        label = labels[start]
        if "-" in label:
            dashed = label.split("-")
            if len(dashed) == 4:
                candidate = ".".join(dashed)
                parsed = _parse_legacy_ipv4(candidate)
                if parsed is not None and _private_or_special_ip(str(parsed)) is not None:
                    return True
    return False


@dataclass
class NetworkPolicy:
    allow_http: bool = False
    allow_https: bool = True
    allow_ftp: bool = False
    allow_gopher: bool = False
    allow_localhost: bool = False
    allow_private: bool = False
    allow_hosts: List[str] = field(default_factory=list)
    deny_hosts: List[str] = field(default_factory=list)
    allow_ports: List[int] = field(default_factory=list)
    deny_ports: List[int] = field(default_factory=list)
    max_url_length: int = 2048
    log_blocked: bool = True
    log_allowed: bool = False
    security_logger: Optional[Callable[[Dict[str, Any]], None]] = None
    usage_callback: Optional[Callable[[Dict[str, Any]], Any]] = None

    def check_url(
        self,
        url: str,
        *,
        context: str = "",
        action: str = "network.request",
    ) -> Tuple[Optional[str], Optional[str]]:
        sanitized, reason = self._sanitize_url(url)
        usage_context = _build_usage_context(url, sanitized, action, context, reason)
        if sanitized is None:
            if self.log_blocked:
                self._log_security(
                    {
                        "event": "network_block",
                        "action": action,
                        "context": context,
                        "url": url,
                        "reason": reason,
                    }
                )
            self._record_usage(usage_context, allowed=False, reason=reason)
            return None, reason
        usage_allowed, usage_reason = self._record_usage(
            usage_context,
            allowed=True,
            reason=None,
        )
        if not usage_allowed:
            block_reason = usage_reason or "usage_callback_denied"
            if self.log_blocked:
                self._log_security(
                    {
                        "event": "network_block",
                        "action": action,
                        "context": context,
                        "url": sanitized,
                        "reason": block_reason,
                    }
                )
            return None, block_reason
        if self.log_allowed:
            self._log_security(
                {
                    "event": "network_allow",
                    "action": action,
                    "context": context,
                    "url": sanitized,
                }
            )
        return sanitized, None

    def allows_host(self, host: str) -> bool:
        normalized = self._normalize_host(host)
        if not normalized:
            return False
        if _is_obvious_dns_ssrf_host(normalized):
            return False
        if self._is_denied_host(normalized):
            return False
        if self.allow_hosts and not self._is_allowed_host(normalized):
            return False
        if self._is_localhost(normalized):
            return self.allow_localhost
        if self._is_private_host(normalized):
            return self.allow_private
        return True

    def _sanitize_url(self, raw_url: str) -> Tuple[Optional[str], Optional[str]]:
        if not isinstance(raw_url, str):
            return None, "invalid_url"
        if not raw_url:
            return None, "empty_url"
        url = raw_url.strip()
        if not url:
            return None, "empty_url"
        if len(url) > self.max_url_length:
            return None, "url_too_long"
        if any(ord(char) < 32 or ord(char) == 127 for char in url):
            return None, "malformed_url"
        try:
            parsed = urllib.parse.urlsplit(url)
            username = parsed.username
            password = parsed.password
            host = parsed.hostname
        except (TypeError, ValueError):
            return None, "malformed_url"
        scheme = (parsed.scheme or "").lower()
        if scheme not in {"http", "https", "ftp", "gopher"}:
            return None, "unsupported_scheme"
        if scheme == "ftp" and not self.allow_ftp:
            return None, "ftp_blocked"
        if scheme == "gopher" and not self.allow_gopher:
            return None, "gopher_blocked"
        if username or password:
            return None, "credentials_not_allowed"
        if not host:
            return None, "missing_host"
        normalized_host = self._normalize_host(host)
        if not normalized_host:
            return None, "invalid_host"
        if _is_obvious_dns_ssrf_host(normalized_host):
            return None, "dns_ssrf_blocked"
        if self._is_denied_host(normalized_host):
            return None, "host_denied"
        if self.allow_hosts and not self._is_allowed_host(normalized_host):
            return None, "host_not_allowlisted"
        if self._is_localhost(normalized_host):
            if not self.allow_localhost:
                return None, "localhost_blocked"
        elif self._is_private_host(normalized_host):
            if not self.allow_private:
                return None, "private_host_blocked"
        if scheme == "http" and not self.allow_http:
            if not (self.allow_localhost and self._is_localhost(normalized_host)):
                return None, "http_blocked"
        if scheme == "https" and not self.allow_https:
            return None, "https_blocked"

        try:
            explicit_port = parsed.port
        except ValueError:
            return None, "invalid_port"
        authority = parsed.netloc.rsplit("@", 1)[-1]
        if authority.endswith(":"):
            return None, "invalid_port"
        if explicit_port is not None and not 1 <= explicit_port <= 65535:
            return None, "invalid_port"
        port = explicit_port
        if port is None:
            if scheme == "https":
                port = 443
            elif scheme == "http":
                port = 80
            elif scheme == "ftp":
                port = 21
            elif scheme == "gopher":
                port = 70
        if self.deny_ports and port in self.deny_ports:
            return None, "port_denied"
        if self.allow_ports and port not in self.allow_ports:
            return None, "port_not_allowlisted"

        is_ipv6 = False
        try:
            is_ipv6 = ipaddress.ip_address(normalized_host).version == 6
        except ValueError:
            pass
        netloc = f"[{normalized_host}]" if is_ipv6 else normalized_host
        if explicit_port is not None:
            netloc = f"{netloc}:{explicit_port}"
        path = urllib.parse.quote(parsed.path or "", safe="/%:@")
        query = urllib.parse.quote(parsed.query or "", safe="=&%:+/;")
        sanitized = urllib.parse.urlunsplit((scheme, netloc, path, query, ""))
        return sanitized, None

    @staticmethod
    def _normalize_host(host: str) -> Optional[str]:
        if not isinstance(host, str) or not host or host != host.strip():
            return None
        if "%" in host:
            # Zone identifiers make an IPv6 URL interface-specific and are not
            # needed by Chappie's network policy.  Reject them rather than
            # allowing a policy decision to differ from the socket layer.
            return None
        if any(ord(char) < 33 or ord(char) == 127 for char in host):
            return None
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip is not None:
            return str(ip).lower()
        if any(char in host for char in "/\\@?#[]:"):
            return None
        try:
            normalized = host.encode("idna").decode("ascii").lower()
        except Exception:
            return None
        if normalized.endswith("."):
            normalized = normalized[:-1]
        if not normalized or len(normalized) > 253:
            return None
        labels = normalized.split(".")
        if any(
            not label
            or len(label) > 63
            or label.startswith("-")
            or label.endswith("-")
            or any(not (char.isalnum() or char == "-") for char in label)
            for label in labels
        ):
            return None
        return normalized

    @staticmethod
    def _is_localhost(host: str) -> bool:
        if host in {"localhost"}:
            return True
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return False
        return ip.is_loopback

    @staticmethod
    def _is_private_host(host: str) -> bool:
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return False
        return bool(
            ip.is_private
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )

    def _is_allowed_host(self, host: str) -> bool:
        return any(fnmatch.fnmatch(host, pattern.lower()) for pattern in self.allow_hosts)

    def _is_denied_host(self, host: str) -> bool:
        return any(fnmatch.fnmatch(host, pattern.lower()) for pattern in self.deny_hosts)

    def _log_security(self, payload: Dict[str, Any]) -> None:
        logger = self.security_logger or log_security_event
        try:
            logger(payload)
        except Exception:
            return

    def _record_usage(
        self,
        context: Dict[str, Any],
        *,
        allowed: bool,
        reason: Optional[str],
    ) -> Tuple[bool, Optional[str]]:
        if not self.usage_callback:
            return True, None
        payload = dict(context)
        payload["allowed"] = allowed
        if reason:
            payload["reason"] = reason
        try:
            result = self.usage_callback(payload)
        except Exception:
            return False, "usage_callback_error"
        if isinstance(result, bool):
            return (True, None) if result else (False, "usage_callback_denied")
        if isinstance(result, dict):
            decision = result.get("allowed")
            decision_reason = result.get("reason")
        else:
            decision = getattr(result, "allowed", None)
            decision_reason = getattr(result, "reason", None)
        if isinstance(decision, bool):
            if decision:
                return True, None
            return False, str(decision_reason or "usage_callback_denied")
        # A callback that does not make an explicit decision is not evidence
        # that the request is authorized.  This is deliberately fail-closed.
        return False, "usage_callback_no_decision"


def _parse_hosts(values: Iterable[Any]) -> List[str]:
    cleaned: List[str] = []
    for value in values:
        text = str(value or "").strip().lower()
        if text:
            cleaned.append(text)
    return cleaned


def _parse_ports(values: Iterable[Any]) -> List[int]:
    ports: List[int] = []
    for value in values:
        try:
            port = int(value)
        except (TypeError, ValueError):
            continue
        if 1 <= port <= 65535:
            ports.append(port)
    return ports


def load_network_policy(
    settings: Optional[Dict[str, Any]] = None,
    *,
    security_logger: Optional[Callable[[Dict[str, Any]], None]] = None,
    usage_callback: Optional[Callable[[Dict[str, Any]], Any]] = None,
) -> NetworkPolicy:
    payload = settings or {}
    raw = _resolve_policy_payload(payload)
    allow_hosts = _parse_hosts(raw.get("allow_hosts") or [])
    deny_hosts = _parse_hosts(raw.get("deny_hosts") or [])
    allow_ports = _parse_ports(raw.get("allow_ports") or [])
    deny_ports = _parse_ports(raw.get("deny_ports") or [])
    return NetworkPolicy(
        allow_http=bool(raw.get("allow_http", False)),
        allow_https=bool(raw.get("allow_https", True)),
        allow_ftp=bool(raw.get("allow_ftp", False)),
        allow_gopher=bool(raw.get("allow_gopher", False)),
        allow_localhost=bool(raw.get("allow_localhost", False)),
        allow_private=bool(raw.get("allow_private", False)),
        allow_hosts=allow_hosts,
        deny_hosts=deny_hosts,
        allow_ports=allow_ports,
        deny_ports=deny_ports,
        max_url_length=int(raw.get("max_url_length", 2048) or 2048),
        log_blocked=bool(raw.get("log_blocked", True)),
        log_allowed=bool(raw.get("log_allowed", False)),
        security_logger=security_logger,
        usage_callback=usage_callback,
    )


def _resolve_policy_payload(settings: Dict[str, Any]) -> Dict[str, Any]:
    raw = dict(settings.get("network_policy") or {})
    profile = str(settings.get("network_policy_profile") or "custom").strip().lower()
    if profile in {"custom", "default"}:
        return raw
    defaults = NETWORK_POLICY_PROFILES.get(profile)
    if not defaults:
        return raw
    merged = dict(defaults)
    for key in PROFILE_OVERRIDE_KEYS:
        if key in raw:
            merged[key] = raw.get(key)
    return merged


def _build_usage_context(
    raw_url: str,
    sanitized: Optional[str],
    action: str,
    context: str,
    reason: Optional[str],
) -> Dict[str, Any]:
    url = sanitized or raw_url
    base = {
        "action": action,
        "context": context,
        "url": url,
        "host": "",
        "port": None,
        "reason": reason,
    }
    if not isinstance(url, str) or not url:
        return base
    try:
        parsed = urllib.parse.urlsplit(url)
        host = parsed.hostname or ""
        port = parsed.port
    except (TypeError, ValueError):
        return base
    if port is None:
        scheme = (parsed.scheme or "").lower()
        if scheme == "https":
            port = 443
        elif scheme == "http":
            port = 80
        elif scheme == "ftp":
            port = 21
        elif scheme == "gopher":
            port = 70
    base["host"] = host
    base["port"] = port
    return base
