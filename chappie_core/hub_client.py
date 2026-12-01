from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Optional

from chappie_core.network_policy import NetworkPolicy, open_network_url


@dataclass
class HubClientConfig:
    host: str
    port: int
    token: str
    cert_id: str
    scheme: str = "http"
    timeout: float = 10.0


@dataclass
class HubResponse:
    status: int
    payload: Dict[str, Any]
    error: Optional[str] = None


class HubClient:
    def __init__(self, config: HubClientConfig, *, policy: Optional[NetworkPolicy] = None) -> None:
        self.config = config
        self.policy = policy

    def _build_url(self, path: str) -> str:
        cleaned = path if path.startswith("/") else f"/{path}"
        return f"{self.config.scheme}://{self.config.host}:{self.config.port}{cleaned}"

    def _prepare_url(self, path: str) -> str:
        url = self._build_url(path)
        if self.policy is None:
            raise RuntimeError("Network policy is required for hub requests.")
        sanitized, reason = self.policy.check_url(url, context="hub_client", action="hub.request")
        if not sanitized:
            raise RuntimeError(f"Hub request blocked by network policy: {reason}")
        return sanitized

    def _headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.config.token:
            headers["Authorization"] = f"Bearer {self.config.token}"
            headers["X-Chappie-Token"] = self.config.token
        if self.config.cert_id:
            headers["X-Chappie-Cert"] = self.config.cert_id
        return headers

    def request(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> HubResponse:
        url = self._prepare_url(path)
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=self._headers(), method=method.upper())
        try:
            with open_network_url(request, timeout=self.config.timeout) as response:
                body = response.read().decode("utf-8", errors="ignore").strip()
                parsed = json.loads(body) if body else {}
                if not isinstance(parsed, dict):
                    parsed = {"data": parsed}
                return HubResponse(status=response.status, payload=parsed)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore").strip()
            parsed = {}
            if body:
                try:
                    parsed = json.loads(body)
                except Exception:
                    parsed = {"error": body}
            if not isinstance(parsed, dict):
                parsed = {"error": parsed}
            parsed.setdefault("error", exc.reason)
            return HubResponse(status=exc.code, payload=parsed, error=str(exc.reason))
        except urllib.error.URLError as exc:
            reason = str(getattr(exc, "reason", exc))
            return HubResponse(status=0, payload={"error": reason}, error=reason)

    def health(self) -> HubResponse:
        return self.request("GET", "/health")

    def status(self) -> HubResponse:
        return self.request("GET", "/status")

    def list_jobs(self, limit: int = 50) -> HubResponse:
        return self.request("GET", f"/jobs?limit={int(limit)}")

    def read_job(self, job_id: str) -> HubResponse:
        return self.request("GET", f"/jobs/{job_id}")

    def stop_job(self, job_id: str) -> HubResponse:
        return self.request("POST", f"/jobs/{job_id}/stop")

    def run_pipeline(
        self,
        args: list[str],
        *,
        execute: bool = False,
        access_pass: Optional[str] = None,
        access_cert: Optional[str] = None,
    ) -> HubResponse:
        payload: Dict[str, Any] = {"args": args, "execute": bool(execute)}
        if access_pass:
            payload["access_pass"] = access_pass
        if access_cert:
            payload["access_cert"] = access_cert
        return self.request("POST", "/pipeline/run", payload)
