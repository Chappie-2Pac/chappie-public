from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from chappie_core.connectors.base import ConnectorBase, ConnectorResult
from chappie_core.connectors.registry import register_connector


class _WebhookServer(HTTPServer):
    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls,
        *,
        endpoint: str,
        output_dir: Path,
        max_payload_bytes: int,
        max_requests: int,
    ) -> None:
        super().__init__(server_address, handler_cls)
        self.endpoint = endpoint
        self.output_dir = output_dir
        self.max_payload_bytes = max_payload_bytes
        self.max_requests = max_requests
        self.received = 0
        self.last_error: Optional[str] = None


class _WebhookHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        if self.path.rstrip("/") in {"/", self.server.endpoint.rstrip("/")}:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:
        if self.path.rstrip("/") != self.server.endpoint.rstrip("/"):
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            self.send_response(400)
            self.end_headers()
            return
        if length > self.server.max_payload_bytes:
            self.send_response(413)
            self.end_headers()
            return

        raw = self.rfile.read(length)
        payload: Dict[str, Any]
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = {"raw": raw.decode("utf-8", errors="ignore")}

        stamp = time.strftime("%Y%m%d_%H%M%S")
        filename = f"webhook_{stamp}_{self.server.received + 1:04d}.json"
        target = self.server.output_dir / filename
        self.server.output_dir.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        self.server.received += 1
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")


@register_connector
class WebhookConnector(ConnectorBase):
    name = "webhook"
    description = "Start a local webhook receiver and save payloads to disk."
    requires_network = True

    def run(self, *, dry_run: bool, **kwargs: Any) -> ConnectorResult:
        host = str(self.config.get("host") or "127.0.0.1").strip()
        port = int(self.config.get("port", 8090) or 8090)
        endpoint = str(self.config.get("endpoint") or "/webhook").strip() or "/webhook"
        output_dir = Path(
            str(self.config.get("output_dir") or "storage/connectors/webhook")
        ).expanduser()
        max_payload_bytes = int(self.config.get("max_payload_bytes", 1024 * 1024) or 1024 * 1024)
        allow_remote = bool(self.config.get("allow_remote", False))

        if host not in {"127.0.0.1", "localhost"} and not allow_remote:
            return ConnectorResult(
                connector=self.name,
                status="error",
                message="Remote host blocked; set allow_remote=true to bind non-localhost.",
            )
        if not dry_run and self.network_policy is None:
            return ConnectorResult(
                connector=self.name,
                status="error",
                message="Network policy is required for webhook bind.",
            )
        if self.network_policy:
            safe_url, reason = self.network_policy.check_url(
                f"http://{host}:{port}",
                context="webhook_bind",
                action="network.webhook",
            )
            if not safe_url:
                return ConnectorResult(
                    connector=self.name,
                    status="error",
                    message=f"Network policy blocked webhook bind: {reason}",
                )

        if dry_run:
            return ConnectorResult(
                connector=self.name,
                status="dry_run",
                message="dry_run",
                data={"host": host, "port": port, "endpoint": endpoint, "output_dir": str(output_dir)},
            )

        once = bool(kwargs.get("once", False))
        max_iterations = int(kwargs.get("max_iterations", 0) or 0)
        max_requests = int(self.config.get("max_requests", 0) or 0)
        if once and max_requests <= 0:
            max_requests = 1

        server = _WebhookServer(
            (host, port),
            _WebhookHandler,
            endpoint=endpoint,
            output_dir=output_dir,
            max_payload_bytes=max_payload_bytes,
            max_requests=max_requests,
        )
        server.timeout = 1.0

        iterations = 0
        while True:
            iterations += 1
            server.handle_request()
            if max_requests and server.received >= max_requests:
                break
            if once and server.received > 0:
                break
            if max_iterations and iterations >= max_iterations:
                break

        return ConnectorResult(
            connector=self.name,
            status="ok",
            message="completed",
            data={
                "received": server.received,
                "output_dir": str(output_dir),
                "iterations": iterations,
            },
        )
