from __future__ import annotations

import fnmatch
import ipaddress
import urllib.parse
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
    usage_callback: Optional[Callable[[Dict[str, Any]], None]] = None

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
        if self.log_allowed:
            self._log_security(
                {
                    "event": "network_allow",
                    "action": action,
                    "context": context,
                    "url": sanitized,
                }
            )
        self._record_usage(usage_context, allowed=True, reason=None)
        return sanitized, None

    def allows_host(self, host: str) -> bool:
        normalized = self._normalize_host(host)
        if not normalized:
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
        if not raw_url:
            return None, "empty_url"
        url = raw_url.strip()
        if not url:
            return None, "empty_url"
        if len(url) > self.max_url_length:
            return None, "url_too_long"
        parsed = urllib.parse.urlsplit(url)
        scheme = (parsed.scheme or "").lower()
        if scheme not in {"http", "https", "ftp", "gopher"}:
            return None, "unsupported_scheme"
        if scheme == "ftp" and not self.allow_ftp:
            return None, "ftp_blocked"
        if scheme == "gopher" and not self.allow_gopher:
            return None, "gopher_blocked"
        if parsed.username or parsed.password:
            return None, "credentials_not_allowed"
        host = parsed.hostname
        if not host:
            return None, "missing_host"
        normalized_host = self._normalize_host(host)
        if not normalized_host:
            return None, "invalid_host"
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

        port = parsed.port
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

        netloc = normalized_host
        if parsed.port:
            netloc = f"{normalized_host}:{parsed.port}"
        path = urllib.parse.quote(parsed.path or "", safe="/%:@")
        query = urllib.parse.quote(parsed.query or "", safe="=&%:+/;")
        sanitized = urllib.parse.urlunsplit((scheme, netloc, path, query, ""))
        return sanitized, None

    @staticmethod
    def _normalize_host(host: str) -> Optional[str]:
        try:
            return host.encode("idna").decode("ascii").lower().strip(".")
        except Exception:
            return None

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

    def _record_usage(self, context: Dict[str, Any], *, allowed: bool, reason: Optional[str]) -> None:
        if not self.usage_callback:
            return
        payload = dict(context)
        payload["allowed"] = allowed
        if reason:
            payload["reason"] = reason
        try:
            self.usage_callback(payload)
        except Exception:
            return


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
    usage_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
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
    parsed = urllib.parse.urlsplit(url) if url else urllib.parse.urlsplit("")
    host = parsed.hostname or ""
    port = parsed.port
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
    return {
        "action": action,
        "context": context,
        "url": url,
        "host": host,
        "port": port,
        "reason": reason,
    }
