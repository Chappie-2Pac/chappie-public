from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _make_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@dataclass
class SeedPolicy:
    enabled: bool = False
    ratio: float = 0.02
    time_min: int = 15
    upload_kbps: int = 200

    def as_dict(self) -> Dict[str, object]:
        return {
            "enabled": self.enabled,
            "ratio": self.ratio,
            "time_min": self.time_min,
            "upload_kbps": self.upload_kbps,
        }


@dataclass
class TransferJob:
    job_id: str
    source: str
    backend: str
    status: str = "queued"
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    seed_policy: SeedPolicy = field(default_factory=SeedPolicy)
    meta: Dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "job_id": self.job_id,
            "source": self.source,
            "backend": self.backend,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "seed_policy": self.seed_policy.as_dict(),
            "meta": self.meta,
        }


class TransferSupervisor:
    """
    Minimal transfer registry for queued downloads.

    Phase 1: records job metadata + events for background observers.
    """

    def __init__(self, *, events_path: Path, jobs_path: Optional[Path] = None) -> None:
        self.events_path = events_path
        self.jobs_path = jobs_path
        self._jobs: Dict[str, TransferJob] = {}

    def load_jobs(self) -> None:
        if not self.jobs_path or not self.jobs_path.exists():
            return
        try:
            payload = json.loads(self.jobs_path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(payload, list):
            return
        for item in payload:
            if not isinstance(item, dict):
                continue
            job_id = str(item.get("job_id") or "")
            if not job_id:
                continue
            seed = item.get("seed_policy") or {}
            self._jobs[job_id] = TransferJob(
                job_id=job_id,
                source=str(item.get("source") or ""),
                backend=str(item.get("backend") or ""),
                status=str(item.get("status") or "queued"),
                created_at=str(item.get("created_at") or _now_iso()),
                updated_at=str(item.get("updated_at") or _now_iso()),
                seed_policy=SeedPolicy(
                    enabled=bool(seed.get("enabled", False)),
                    ratio=float(seed.get("ratio", 0.02)),
                    time_min=int(seed.get("time_min", 15)),
                    upload_kbps=int(seed.get("upload_kbps", 200)),
                ),
                meta=dict(item.get("meta") or {}),
            )

    def save_jobs(self) -> None:
        if not self.jobs_path:
            return
        payload = [job.to_dict() for job in self._jobs.values()]
        self.jobs_path.parent.mkdir(parents=True, exist_ok=True)
        self.jobs_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_jobs(self) -> List[TransferJob]:
        return list(self._jobs.values())

    def register(
        self,
        source: str,
        backend: str,
        *,
        seed_policy: Optional[SeedPolicy] = None,
        meta: Optional[Dict[str, object]] = None,
    ) -> TransferJob:
        job = TransferJob(
            job_id=_make_id("transfer"),
            source=source,
            backend=backend,
            seed_policy=seed_policy or SeedPolicy(),
            meta=meta or {},
        )
        self._jobs[job.job_id] = job
        self._append_event("transfer_registered", job)
        self.save_jobs()
        return job

    def update_status(self, job_id: str, status: str) -> None:
        job = self._jobs.get(job_id)
        if not job:
            return
        job.status = status
        job.updated_at = _now_iso()
        self._append_event("transfer_status", job)
        self.save_jobs()

    def _append_event(self, event_type: str, job: TransferJob) -> None:
        payload = {
            "event": event_type,
            "job": job.to_dict(),
            "timestamp": _now_iso(),
        }
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def iter_events(self) -> Iterable[dict]:
        if not self.events_path.exists():
            return
        try:
            for line in self.events_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                yield json.loads(line)
        except Exception:
            return
