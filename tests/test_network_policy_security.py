from __future__ import annotations

import json
import socket
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from chappie_core import access_guard_ca
from chappie_core.access_guard_ca import PolicyDecision, build_usage_callback
from chappie_core.hub_client import HubClient, HubClientConfig
from chappie_core.model_manager import download_from_url
from chappie_core.network_policy import NetworkPolicy, open_network_url


def test_usage_callback_denial_blocks_before_request():
    seen = []

    def deny(context):
        seen.append(context)
        return PolicyDecision(False, "scope_violation")

    policy = NetworkPolicy(
        allow_https=True,
        log_blocked=False,
        usage_callback=deny,
    )

    safe_url, reason = policy.check_url(
        "https://example.com/resource",
        context="security-test",
        action="network.search",
    )

    assert safe_url is None
    assert reason == "scope_violation"
    assert seen and seen[0]["allowed"] is True


@pytest.mark.parametrize(
    "callback, expected_reason",
    [
        (lambda _context: None, "usage_callback_no_decision"),
        (lambda _context: False, "usage_callback_denied"),
    ],
)
def test_usage_callback_is_fail_closed(callback, expected_reason):
    policy = NetworkPolicy(allow_https=True, log_blocked=False, usage_callback=callback)

    safe_url, reason = policy.check_url("https://example.com/")

    assert safe_url is None
    assert reason == expected_reason


def test_usage_callback_exception_is_fail_closed():
    def broken(_context):
        raise RuntimeError("callback unavailable")

    policy = NetworkPolicy(allow_https=True, log_blocked=False, usage_callback=broken)

    safe_url, reason = policy.check_url("https://example.com/")

    assert safe_url is None
    assert reason == "usage_callback_error"


def test_build_usage_callback_returns_ca_decision(monkeypatch):
    class FakeCA:
        def __init__(self, *, settings):
            self.settings = settings

        def record_usage(self, cert_id, context):
            assert cert_id == "cert-1"
            assert context["action"] == "network.search"
            return PolicyDecision(False, "cert_revoked")

    monkeypatch.setattr(access_guard_ca, "AccessGuardCA", FakeCA)
    callback = build_usage_callback({"access_guard_ca": {}}, "cert-1")

    assert callback is not None
    decision = callback({"action": "network.search"})
    assert decision.allowed is False
    assert decision.reason == "cert_revoked"


@pytest.mark.parametrize(
    "url",
    [
        "https://[::1",
        "https://[gg::1]/",
        "https://example.com:bad/",
        "https://example.com:99999/",
        "https://example.com:/",
        "https://exa mple.com/",
        "https://example.com\x00/",
    ],
)
def test_malformed_urls_are_blocked_without_crashing(url):
    policy = NetworkPolicy(allow_https=True, log_blocked=False)

    safe_url, reason = policy.check_url(url)

    assert safe_url is None
    assert reason


def test_ipv6_url_is_safely_bracketed():
    policy = NetworkPolicy(allow_https=True, allow_localhost=True, log_blocked=False)

    safe_url, reason = policy.check_url("https://[::1]:8443/path?q=1")

    assert reason is None
    assert safe_url == "https://[::1]:8443/path?q=1"


def test_ipv6_zone_identifier_is_rejected():
    policy = NetworkPolicy(allow_https=True, allow_private=True, log_blocked=False)

    safe_url, reason = policy.check_url("https://[fe80::1%25eth0]/")

    assert safe_url is None
    assert reason == "invalid_host"


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1.nip.io",
        "127-0-0-1.sslip.io",
        "2130706433.nip.io",
        "foo.localtest.me",
        "127.0.0.1.example.test",
    ],
)
def test_obvious_dns_ssrf_hosts_are_blocked_without_dns(monkeypatch, host):
    def fail_if_dns_is_used(*_args, **_kwargs):
        pytest.fail("network policy must not resolve DNS during URL validation")

    monkeypatch.setattr(socket, "getaddrinfo", fail_if_dns_is_used)
    policy = NetworkPolicy(
        allow_https=True,
        allow_localhost=True,
        allow_private=True,
        log_blocked=False,
    )

    safe_url, reason = policy.check_url(f"https://{host}/")

    assert safe_url is None
    assert reason == "dns_ssrf_blocked"
    assert policy.allows_host(host) is False


def test_literal_localhost_remains_available_when_explicitly_allowed():
    policy = NetworkPolicy(allow_https=True, allow_localhost=True, log_blocked=False)

    safe_url, reason = policy.check_url("https://localhost:8443/")

    assert reason is None
    assert safe_url == "https://localhost:8443/"


def test_model_download_does_not_run_after_usage_callback_denial(monkeypatch, tmp_path):
    calls = []

    def fake_urlretrieve(*args, **kwargs):
        calls.append((args, kwargs))

    monkeypatch.setattr("chappie_core.model_manager.urllib.request.urlretrieve", fake_urlretrieve)
    policy = NetworkPolicy(
        allow_https=True,
        log_blocked=False,
        usage_callback=lambda _context: PolicyDecision(False, "cert_revoked"),
    )

    with pytest.raises(ValueError, match="cert_revoked"):
        download_from_url(
            "https://example.com/model.bin",
            tmp_path,
            policy=policy,
        )

    assert calls == []


def test_network_opener_rejects_redirect_before_following_target():
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format, *_args):
            return

        def do_GET(self):
            hits.append(self.path)
            if self.path == "/start":
                self.send_response(302)
                self.send_header("Location", "/blocked")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"unexpected")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/start"
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            open_network_url(urllib.request.Request(url), timeout=2)
        assert exc_info.value.code == 302
        assert hits == ["/start"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_model_download_requires_a_policy_before_creating_destination(tmp_path):
    with pytest.raises(ValueError, match="Network policy is required"):
        download_from_url("https://example.com/model.bin", tmp_path)
    assert not (tmp_path / "model.bin").exists()


def test_hub_client_requires_a_policy_before_request():
    client = HubClient(
        HubClientConfig(
            host="127.0.0.1",
            port=8844,
            token="token",
            cert_id="cert",
        )
    )

    with pytest.raises(RuntimeError, match="Network policy is required"):
        client.health()
