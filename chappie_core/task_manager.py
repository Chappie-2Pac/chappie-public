from __future__ import annotations

import os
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
        return f"{self.task_id} {self.status} {self.label} ({runtime}s)"


class TaskManager:
    def __init__(
        self,
        *,
        log_dir: Path,
        on_update: Optional[Callable[[List[TaskRecord]], None]] = None,
    ) -> None:
        self.log_dir = log_dir
        self.on_update = on_update
        self._tasks: Dict[str, TaskRecord] = {}
        self._processes: Dict[str, subprocess.Popen] = {}
        self._counter = 0
        self._lock = threading.Lock()

    def start_task(self, command: List[str], *, label: str) -> TaskRecord:
        with self._lock:
            self._counter += 1
            task_id = f"task_{self._counter:03d}"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.log_dir / f"{task_id}.log"
        log_handle = log_path.open("w", encoding="utf-8")
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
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
        self._notify()
        watcher = threading.Thread(
            target=self._watch_task,
            args=(task_id, process, log_handle),
            daemon=True,
        )
        watcher.start()
        return record

    def list_tasks(self) -> List[TaskRecord]:
        with self._lock:
            return sorted(self._tasks.values(), key=lambda item: item.started_at)

    def latest_running(self) -> Optional[TaskRecord]:
        tasks = [task for task in self.list_tasks() if task.status == "running"]
        if not tasks:
            return None
        return tasks[-1]

    def stop_task(self, task_id: str) -> bool:
        with self._lock:
            process = self._processes.get(task_id)
        if not process or process.poll() is not None:
            return False
        return self._send_interrupt(process.pid)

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
        self._notify()

    def _notify(self) -> None:
        if not self.on_update:
            return
        try:
            self.on_update(self.list_tasks())
        except Exception:
            return

    def _send_interrupt(self, pid: int) -> bool:
        try:
            if os.name == "posix":
                os.killpg(pid, signal.SIGINT)
            else:
                os.kill(pid, signal.SIGINT)
            return True
        except Exception:
            return False
