from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from chappie_core.access_guard_ca import AccessGuardCA
from chappie_core.event_log import append_event
from chappie_core.log_router import log_security_event
from chappie_core.settings_store import SETTINGS_PATH, load_settings, save_settings

HUB_ROOT = Path("storage") / "hub"
JOBS_DIR = HUB_ROOT / "jobs"
LOGS_DIR = HUB_ROOT / "logs"
EVENTS_PATH = HUB_ROOT / "jobs_events.jsonl"


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _is_local_host(host: str) -> bool:
    lowered = (host or "").strip().lower()
    return lowered in {"127.0.0.1", "localhost", "::1"}


def _resolve_request_host_port(
    host_header: str,
    server_address: Tuple[str, int],
) -> Tuple[str, Optional[int]]:
    text = (host_header or "").strip()
    if not text:
        return server_address[0], server_address[1]
    if text.startswith("[") and "]" in text:
        host_part, _, rest = text[1:].partition("]")
        port_val: Optional[int] = None
        if rest.startswith(":") and rest[1:].isdigit():
            port_val = int(rest[1:])
        return host_part, port_val or server_address[1]
    if ":" in text:
        host_part, _, port_part = text.rpartition(":")
        if port_part.isdigit():
            return host_part, int(port_part)
    return text, server_address[1]


def _map_hub_action(path: str) -> str:
    if path == "/health":
        return "hub.health"
    if path == "/status":
        return "hub.status"
    if path == "/jobs":
        return "hub.jobs.list"
    if path.startswith("/jobs/") and path.endswith("/stop"):
        return "hub.jobs.stop"
    if path.startswith("/jobs/"):
        return "hub.jobs.read"
    if path == "/pipeline/run":
        return "pipeline.run"
    if path.startswith("/email"):
        return "hub.email"
    if path.startswith("/backup"):
        return "hub.backup"
    return "hub.request"


def _sanitize_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    redacted = {}
    for key, value in payload.items():
        key_lower = str(key).lower()
        if key_lower in {"access_pass", "access_cert", "password", "token", "secret"}:
            redacted[key] = "***"
        elif key_lower.endswith("_password") or key_lower.endswith("_token"):
            redacted[key] = "***"
        else:
            redacted[key] = value
    return redacted


def _filter_pipeline_args(args: List[str]) -> Tuple[List[str], List[str]]:
    allowed_prefixes = ("--pipeline-", "--searx-url", "--qb-", "--qb-cli-", "--allow-cpu")
    allowed_flags = {"--no-run-settings"}
    filtered: List[str] = []
    errors: List[str] = []
    for arg in args:
        text = str(arg)
        if text.startswith("--"):
            if text in allowed_flags or text.startswith(allowed_prefixes):
                filtered.append(text)
            else:
                errors.append(f"Disallowed flag: {text}")
        else:
            filtered.append(text)
    return filtered, errors


def _format_hub_human_line(event: Dict[str, Any]) -> Optional[str]:
    label = str(event.get("event") or "")
    if not label:
        return None
    timestamp = event.get("timestamp") or _now_iso()
    job_id = event.get("job_id") or "-"
    kind = event.get("kind") or "-"
    status = event.get("status") or "-"
    if label == "job_created":
        return f"{timestamp} HUB JOB CREATED id={job_id} kind={kind}"
    if label == "job_updated":
        return f"{timestamp} HUB JOB UPDATED id={job_id} status={status}"
    return None


def _append_hub_human_log(event: Dict[str, Any]) -> None:
    line = _format_hub_human_line(event)
    if not line:
        return
    path = HUB_ROOT / "human_log.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


@dataclass
class HubServerConfig:
    host: str
    port: int
    token: str
    require_token: bool = True
    require_access_guard: bool = True
    allow_remote: bool = False
    log_requests: bool = False


class HubJobRegistry:
    def __init__(self, root: Path = HUB_ROOT) -> None:
        self.root = Path(root)
        self.jobs_dir = self.root / "jobs"
        self.logs_dir = self.root / "logs"
        self.events_path = self.root / "jobs_events.jsonl"
        self._lock = threading.Lock()
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def _job_path(self, job_id: str) -> Path:
        return self.jobs_dir / f"{job_id}.json"

    def _write_job(self, job: Dict[str, Any]) -> None:
        path = self._job_path(job["id"])
        path.write_text(json.dumps(job, ensure_ascii=True, indent=2), encoding="utf-8")

    def _append_event(self, event: Dict[str, Any]) -> None:
        payload = dict(event)
        payload.setdefault("timestamp", _now_iso())
        append_event(self.events_path, payload)
        _append_hub_human_log(payload)

    def create_job(
        self,
        kind: str,
        payload: Dict[str, Any],
        *,
        status: str = "queued",
        note: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            job_id = uuid.uuid4().hex[:12]
            job = {
                "id": job_id,
                "kind": kind,
                "status": status,
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
                "payload": _sanitize_payload(payload),
            }
            if note:
                job["note"] = note
            self._write_job(job)
            self._append_event({"event": "job_created", "job_id": job_id, "kind": kind})
            return job

    def update_job(self, job_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self.read_job(job_id)
            if not job:
                return None
            job.update(fields)
            job["updated_at"] = _now_iso()
            self._write_job(job)
            self._append_event(
                {"event": "job_updated", "job_id": job_id, "status": job.get("status")}
            )
            return job

    def read_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        path = self._job_path(job_id)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def list_jobs(self, limit: int = 50) -> List[Dict[str, Any]]:
        jobs: List[Dict[str, Any]] = []
        paths = sorted(self.jobs_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in paths[: max(1, limit)]:
            try:
                jobs.append(json.loads(path.read_text(encoding="utf-8")))
            except Exception:
                continue
        return jobs


@dataclass
class RunningJob:
    job_id: str
    process: subprocess.Popen
    log_handle: Any


class HubJobRunner:
    def __init__(self, registry: HubJobRegistry) -> None:
        self.registry = registry
        self._lock = threading.Lock()
        self._running: Dict[str, RunningJob] = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                items = list(self._running.items())
            for job_id, running in items:
                proc = running.process
                code = proc.poll()
                if code is None:
                    continue
                status = "completed" if code == 0 else "failed"
                self.registry.update_job(
                    job_id,
                    status=status,
                    exit_code=code,
                    finished_at=_now_iso(),
                )
                try:
                    running.log_handle.close()
                except Exception:
                    pass
                with self._lock:
                    self._running.pop(job_id, None)
            self._stop.wait(1.0)

    def shutdown(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)

    def start_pipeline(
        self,
        job: Dict[str, Any],
        args: List[str],
        *,
        access_pass: Optional[str] = None,
        access_cert: Optional[str] = None,
    ) -> Optional[str]:
        run_chappie = Path(__file__).resolve().parents[1] / "scripts" / "run_chappie.py"
        cmd = [
            sys.executable,
            str(run_chappie),
            "--mode",
            "llm-pipeline",
            "--no-run-settings",
        ]
        cmd.extend(args)
        log_path = self.registry.logs_dir / f"job_{job['id']}.log"
        env = os.environ.copy()
        if access_pass:
            env["CHAPPIE_ACCESS_PASS"] = access_pass
        if access_cert:
            env["CHAPPIE_ACCESS_CERT"] = access_cert
        try:
            log_handle = log_path.open("a", encoding="utf-8")
            proc = subprocess.Popen(
                cmd,
                stdout=log_handle,
                stderr=log_handle,
                env=env,
            )
        except Exception as exc:
            return str(exc)
        running = RunningJob(job_id=job["id"], process=proc, log_handle=log_handle)
        with self._lock:
            self._running[job["id"]] = running
        self.registry.update_job(
            job["id"],
            status="running",
            pid=proc.pid,
            log_path=str(log_path),
            command=cmd[:4] + ["..."],
            started_at=_now_iso(),
        )
        return None

    def stop_job(self, job_id: str) -> Optional[str]:
        with self._lock:
            running = self._running.get(job_id)
        if not running:
            return "not_running"
        try:
            running.process.terminate()
        except Exception as exc:
            return str(exc)
        self.registry.update_job(job_id, status="stopping")
        return None


class HubHTTPServer(ThreadingHTTPServer):
    def __init__(self, server_address: Tuple[str, int], handler, context: Dict[str, Any]):
        super().__init__(server_address, handler)
        self.context = context


class HubRequestHandler(BaseHTTPRequestHandler):
    server: HubHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        config: HubServerConfig = self.server.context["config"]
        if not config.log_requests:
            return
        super().log_message(format, *args)

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            return {}
        return payload if isinstance(payload, dict) else {}

    def _extract_token(self) -> Optional[str]:
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth.split(None, 1)[1].strip()
        return self.headers.get("X-Chappie-Token") or self.headers.get("X-Api-Token")

    def _extract_cert(self, payload: Optional[Dict[str, Any]] = None) -> Optional[str]:
        header_cert = self.headers.get("X-Chappie-Cert") or self.headers.get("X-Access-Cert")
        if header_cert:
            return header_cert.strip()
        if payload:
            value = payload.get("access_cert")
            if value:
                return str(value).strip()
        return None

    def _authorize(self, path: str, payload: Optional[Dict[str, Any]] = None) -> Optional[str]:
        config: HubServerConfig = self.server.context["config"]
        if path == "/health":
            return None
        if config.require_token:
            token = self._extract_token()
            if not (token and token == config.token):
                return "unauthorized"
        if config.require_access_guard:
            reason = self._check_access_guard(path, payload)
            if reason:
                return reason
        return None

    def _check_access_guard(self, path: str, payload: Optional[Dict[str, Any]]) -> Optional[str]:
        cert_id = self._extract_cert(payload)
        if not cert_id:
            log_security_event({"event": "hub_access_guard_missing", "path": path})
            return "access_cert_missing"
        ca: Optional[AccessGuardCA] = self.server.context.get("access_guard_ca")
        if not ca:
            log_security_event({"event": "hub_access_guard_unavailable", "path": path})
            return "access_guard_ca_unavailable"
        cert, reason = ca.verify(cert_id)
        if not cert:
            log_security_event(
                {"event": "hub_access_guard_invalid", "path": path, "reason": reason or "invalid"}
            )
            return reason or "access_cert_invalid"
        host, port = _resolve_request_host_port(self.headers.get("Host", ""), self.server.server_address)
        action = _map_hub_action(path)
        decision = ca.record_usage(
            cert_id,
            {
                "action": action,
                "context": "hub",
                "host": host,
                "port": port,
            },
        )
        if not decision.allowed:
            log_security_event(
                {
                    "event": "hub_access_guard_blocked",
                    "path": path,
                    "reason": decision.reason,
                }
            )
            return decision.reason
        self.server.context["last_access_cert"] = cert_id
        return None

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        error = self._authorize(path)
        if error:
            self._send_json(401, {"error": error})
            return

        registry: HubJobRegistry = self.server.context["registry"]
        if path == "/health":
            self._send_json(200, {"status": "ok", "time": _now_iso()})
            return
        if path == "/status":
            started = self.server.context["started_at"]
            jobs = registry.list_jobs(limit=200)
            running = sum(1 for job in jobs if job.get("status") == "running")
            self._send_json(
                200,
                {
                    "status": "ok",
                    "time": _now_iso(),
                    "started_at": started,
                    "jobs_total": len(jobs),
                    "jobs_running": running,
                },
            )
            return
        if path == "/jobs":
            query = parse_qs(parsed.query or "")
            try:
                limit = int(query.get("limit", ["50"])[0])
            except (TypeError, ValueError):
                limit = 50
            self._send_json(200, {"jobs": registry.list_jobs(limit=limit)})
            return
        if path.startswith("/jobs/"):
            job_id = path.split("/", 2)[2]
            job = registry.read_job(job_id)
            if not job:
                self._send_json(404, {"error": "job_not_found"})
                return
            self._send_json(200, job)
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        payload = self._read_json()
        error = self._authorize(path, payload)
        if error:
            self._send_json(401, {"error": error})
            return
        registry: HubJobRegistry = self.server.context["registry"]
        runner: HubJobRunner = self.server.context["runner"]

        if path == "/pipeline/run":
            args = payload.get("args") or []
            if not isinstance(args, list):
                self._send_json(400, {"error": "args_must_be_list"})
                return
            filtered, errors = _filter_pipeline_args([str(item) for item in args])
            if errors:
                self._send_json(400, {"error": "invalid_args", "details": errors})
                return
            execute = bool(payload.get("execute", False))
            note = None if execute else "queued_only"
            job = registry.create_job("pipeline", payload, status="queued", note=note)
            if execute:
                access_pass = payload.get("access_pass")
                access_cert = payload.get("access_cert") or self._extract_cert(payload)
                error = runner.start_pipeline(
                    job,
                    filtered,
                    access_pass=access_pass,
                    access_cert=access_cert,
                )
                if error:
                    registry.update_job(job["id"], status="failed", error=error)
                    job = registry.read_job(job["id"]) or job
                    self._send_json(500, job)
                    return
                job = registry.read_job(job["id"]) or job
            self._send_json(200, job)
            return

        if path == "/email/send":
            job = registry.create_job("email", payload, status="queued", note="not_implemented")
            self._send_json(200, job)
            return

        if path == "/backup/run":
            job = registry.create_job("backup", payload, status="queued", note="not_implemented")
            self._send_json(200, job)
            return

        if path.startswith("/jobs/") and path.endswith("/stop"):
            job_id = path.split("/", 2)[2].split("/")[0]
            error = runner.stop_job(job_id)
            if error == "not_running":
                self._send_json(404, {"error": "job_not_running"})
                return
            if error:
                self._send_json(500, {"error": error})
                return
            job = registry.read_job(job_id)
            self._send_json(200, job or {"id": job_id, "status": "stopping"})
            return

        self._send_json(404, {"error": "not_found"})


def _resolve_hub_config(
    settings: Dict[str, Any],
    *,
    host: Optional[str] = None,
    port: Optional[int] = None,
    token: Optional[str] = None,
    allow_remote: bool = False,
    require_access_guard: Optional[bool] = None,
) -> HubServerConfig:
    resolved_host = host or settings.get("hub_host") or "127.0.0.1"
    resolved_port = int(port or settings.get("hub_port") or 8844)
    resolved_token = token or settings.get("hub_token") or ""
    require_token = bool(settings.get("hub_require_token", True))
    if require_access_guard is None:
        require_access_guard = bool(settings.get("hub_require_access_guard", True))
    allow_remote = bool(allow_remote or settings.get("hub_allow_remote", False))

    if not _is_local_host(resolved_host) and not allow_remote:
        raise RuntimeError("Hub server refuses non-localhost bind without --hub-allow-remote.")

    if require_token and not resolved_token:
        resolved_token = secrets.token_hex(16)
        settings["hub_token"] = resolved_token
        save_settings(settings, SETTINGS_PATH)

    return HubServerConfig(
        host=resolved_host,
        port=resolved_port,
        token=resolved_token,
        require_token=require_token,
        require_access_guard=bool(require_access_guard),
        allow_remote=allow_remote,
        log_requests=bool(settings.get("hub_log_requests", False)),
    )


def run_hub_server(
    *,
    settings: Optional[Dict[str, Any]] = None,
    host: Optional[str] = None,
    port: Optional[int] = None,
    token: Optional[str] = None,
    allow_remote: bool = False,
    require_access_guard: Optional[bool] = None,
) -> None:
    settings = settings or load_settings(SETTINGS_PATH)
    config = _resolve_hub_config(
        settings,
        host=host,
        port=port,
        token=token,
        allow_remote=allow_remote,
        require_access_guard=require_access_guard,
    )
    registry = HubJobRegistry()
    runner = HubJobRunner(registry)
    access_guard_ca = AccessGuardCA(settings=settings)
    context = {
        "config": config,
        "registry": registry,
        "runner": runner,
        "access_guard_ca": access_guard_ca,
        "started_at": _now_iso(),
    }
    try:
        server = HubHTTPServer((config.host, config.port), HubRequestHandler, context=context)
    except PermissionError as exc:
        log_security_event(
            {
                "event": "hub_bind_failed",
                "host": config.host,
                "port": config.port,
                "error": str(exc),
                "reason": "permission",
            }
        )
        print("[Hub] Socket bind blocked by system policy; hub server not started.")
        return
    except OSError as exc:
        log_security_event(
            {
                "event": "hub_bind_failed",
                "host": config.host,
                "port": config.port,
                "error": str(exc),
                "reason": "oserror",
            }
        )
        print(f"[Hub] Failed to bind {config.host}:{config.port} ({exc}).")
        return

    print(
        f"[Hub] Listening on http://{config.host}:{config.port} "
        f"(token={'set' if config.token else 'disabled'}, access_guard={'on' if config.require_access_guard else 'off'})"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[Hub] Shutdown requested.")
    finally:
        server.shutdown()
        runner.shutdown()
