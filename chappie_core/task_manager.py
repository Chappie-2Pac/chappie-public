from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional


@dataclass
class TaskRecord:
    task_id: str
    label: str
    command: List[str]
    pid: int
    log_path: Path
    started_at: float
    status: str = "running"
    return_code: Optional[int] = None
    ended_at: Optional[float] = None

    def summary(self) -> str:
        runtime = int(time.time() - self.started_at)
        return f"{self.task_id} {self.status} pid={self.pid} {self.label} ({runtime}s)"

    def to_dict(self) -> Dict[str, object]:
        return {
            "task_id": self.task_id,
            "label": self.label,
            "command": list(self.command),
            "pid": self.pid,
            "log_path": str(self.log_path),
            "started_at": self.started_at,
            "status": self.status,
            "return_code": self.return_code,
            "ended_at": self.ended_at,
        }


class TaskManager:
    def __init__(
        self,
        *,
        log_dir: Path,
        on_update: Optional[Callable[[List[TaskRecord]], None]] = None,
        state_path: Optional[Path] = None,
    ) -> None:
        self.log_dir = log_dir
        self.on_update = on_update
        self.state_path = state_path or (log_dir / "tasks.json")
        self._tasks: Dict[str, TaskRecord] = {}
        self._processes: Dict[str, subprocess.Popen] = {}
        self._counter = 0
        self._lock = threading.Lock()
        self._load_state()
        self._sync_counter_with_logs()

    def start_task(
        self,
        command: List[str],
        *,
        label: str,
        stdin_mode: str = "pipe",
    ) -> TaskRecord:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        log_handle = None
        while True:
            task_id = self._next_task_id()
            log_path = self.log_dir / f"{task_id}.log"
            try:
                log_handle = log_path.open("x", encoding="utf-8")
                break
            except FileExistsError:
                with self._lock:
                    try:
                        suffix = int(task_id.split("_")[-1])
                    except (ValueError, IndexError):
                        suffix = 0
                    if suffix > self._counter:
                        self._counter = suffix
        if log_handle is None:
            raise RuntimeError("Failed to allocate task log file.")
        stdin = subprocess.DEVNULL
        if stdin_mode == "pipe":
            stdin = subprocess.PIPE
        elif stdin_mode == "inherit":
            stdin = None
        process = subprocess.Popen(
            command,
            stdin=stdin,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            text=True,
        )
        record = TaskRecord(
            task_id=task_id,
            label=label,
            command=list(command),
            pid=process.pid,
            log_path=log_path,
            started_at=time.time(),
        )
        with self._lock:
            self._tasks[task_id] = record
            self._processes[task_id] = process
        self._save_state()
        self._notify()
        watcher = threading.Thread(
            target=self._watch_task,
            args=(task_id, process, log_handle),
            daemon=True,
        )
        watcher.start()
        return record

    def send_input(self, task_id: str, text: str) -> bool:
        with self._lock:
            process = self._processes.get(task_id)
        if not process or process.poll() is not None:
            return False
        if not process.stdin:
            return False
        try:
            process.stdin.write(text)
            process.stdin.flush()
            return True
        except Exception:
            return False

    def list_tasks(self) -> List[TaskRecord]:
        self._refresh_detached_tasks()
        with self._lock:
            return sorted(self._tasks.values(), key=lambda item: item.started_at)

    def get_task(self, task_id: str) -> Optional[TaskRecord]:
        with self._lock:
            return self._tasks.get(task_id)

    def latest_running(self) -> Optional[TaskRecord]:
        tasks = [task for task in self.list_tasks() if task.status == "running"]
        if not tasks:
            return None
        return tasks[-1]

    def stop_task(self, task_id: str) -> bool:
        with self._lock:
            process = self._processes.get(task_id)
            record = self._tasks.get(task_id)
        if process and process.poll() is None:
            return self._send_interrupt(process.pid)
        if record and record.status == "running":
            return self._send_interrupt(record.pid)
        return False

    def stop_latest(self) -> bool:
        latest = self.latest_running()
        if not latest:
            return False
        return self.stop_task(latest.task_id)

    def tail_log(self, task_id: str, *, lines: int = 20) -> Optional[str]:
        record = self._tasks.get(task_id)
        if not record:
            return None
        if not record.log_path.exists():
            return None
        raw = record.log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(raw[-lines:])

    def _watch_task(
        self,
        task_id: str,
        process: subprocess.Popen,
        log_handle,
    ) -> None:
        return_code = process.wait()
        try:
            if process.stdin:
                process.stdin.close()
        except Exception:
            pass
        try:
            log_handle.close()
        except Exception:
            pass
        with self._lock:
            record = self._tasks.get(task_id)
            if record:
                record.return_code = return_code
                record.ended_at = time.time()
                record.status = "completed" if return_code == 0 else "failed"
            self._processes.pop(task_id, None)
        self._save_state()
        self._notify()

    def _notify(self) -> None:
        if not self.on_update:
            return
        try:
            self.on_update(self.list_tasks())
        except Exception:
            return

    def _save_state(self) -> None:
        if not self.state_path:
            return
        with self._lock:
            payload = [record.to_dict() for record in self._tasks.values()]
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.state_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        tmp_path.replace(self.state_path)

    def _load_state(self) -> None:
        if not self.state_path or not self.state_path.exists():
            return
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(payload, list):
            return
        now = time.time()
        with self._lock:
            for item in payload:
                if not isinstance(item, dict):
                    continue
                task_id = str(item.get("task_id") or "").strip()
                if not task_id:
                    continue
                record = TaskRecord(
                    task_id=task_id,
                    label=str(item.get("label") or ""),
                    command=list(item.get("command") or []),
                    pid=int(item.get("pid") or 0),
                    log_path=Path(str(item.get("log_path") or "")),
                    started_at=float(item.get("started_at") or now),
                    status=str(item.get("status") or "running"),
                    return_code=item.get("return_code"),
                    ended_at=item.get("ended_at"),
                )
                if record.status == "running" and not self._pid_running(record.pid):
                    record.status = "unknown"
                    if record.ended_at is None:
                        record.ended_at = now
                self._tasks[task_id] = record
                try:
                    suffix = int(task_id.split("_")[-1])
                except (ValueError, IndexError):
                    continue
                if suffix > self._counter:
                    self._counter = suffix

    def _sync_counter_with_logs(self) -> None:
        if not self.log_dir.exists():
            return
        max_counter = self._counter
        for path in self.log_dir.glob("task_*.log"):
            match = re.match(r"task_(\d+)\.log$", path.name)
            if not match:
                continue
            try:
                value = int(match.group(1))
            except ValueError:
                continue
            if value > max_counter:
                max_counter = value
        self._counter = max_counter

    def _next_task_id(self) -> str:
        with self._lock:
            self._sync_counter_with_logs()
            while True:
                self._counter += 1
                task_id = f"task_{self._counter:03d}"
                log_path = self.log_dir / f"{task_id}.log"
                if task_id not in self._tasks and not log_path.exists():
                    return task_id

    def _refresh_detached_tasks(self) -> None:
        now = time.time()
        updated = False
        with self._lock:
            for task_id, record in self._tasks.items():
                if record.status != "running":
                    continue
                if task_id in self._processes:
                    continue
                if not self._pid_running(record.pid):
                    record.status = "unknown"
                    record.ended_at = record.ended_at or now
                    updated = True
        if updated:
            self._save_state()

    def _send_interrupt(self, pid: int) -> bool:
        try:
            if os.name == "posix":
                os.killpg(pid, signal.SIGINT)
            else:
                os.kill(pid, signal.SIGINT)
            return True
        except Exception:
            return False

    @staticmethod
    def _pid_running(pid: int) -> bool:
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
        except Exception:
            return False
        return True
