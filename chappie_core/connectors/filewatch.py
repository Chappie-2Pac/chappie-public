from __future__ import annotations

import json
import sys
import time
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from chappie_core.connectors.base import ConnectorBase, ConnectorResult
from chappie_core.connectors.registry import register_connector

ROOT = Path(__file__).resolve().parents[2]


def _iter_files(root: Path, *, recursive: bool, exts: Optional[Set[str]]) -> Iterable[Path]:
    if recursive:
        iterator = root.rglob("*")
    else:
        iterator = root.glob("*")
    for path in iterator:
        if not path.is_file():
            continue
        if exts is not None and path.suffix.lower() not in exts:
            continue
        yield path


def _load_state(path: Path) -> Set[str]:
    if not path.exists():
        return set()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    if isinstance(payload, list):
        return {str(item) for item in payload}
    return set()


def _save_state(path: Path, seen: Set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(seen), ensure_ascii=True, indent=2), encoding="utf-8")


@register_connector
class FileWatchConnector(ConnectorBase):
    name = "filewatch"
    description = "Watch a directory for new files and optionally trigger pipeline runs."

    def run(self, *, dry_run: bool, **kwargs: Any) -> ConnectorResult:
        watch_dir = str(self.config.get("watch_dir") or "").strip()
        if not watch_dir:
            return ConnectorResult(
                connector=self.name,
                status="error",
                message="Missing watch_dir in connector config.",
            )
        root = Path(watch_dir).expanduser()
        if not root.exists():
            return ConnectorResult(
                connector=self.name,
                status="error",
                message=f"watch_dir not found: {root}",
            )

        extensions = self.config.get("extensions")
        exts = None
        if isinstance(extensions, list) and extensions:
            exts = {f".{str(ext).lstrip('.')}".lower() for ext in extensions}

        recursive = bool(self.config.get("recursive", True))
        interval = float(self.config.get("interval", 10.0) or 10.0)
        pipeline_on_new = bool(self.config.get("pipeline_on_new", False))
        pipeline_args = self.config.get("pipeline_args") or []
        if not isinstance(pipeline_args, list):
            pipeline_args = []

        state_path = Path(
            str(self.config.get("state_path") or "storage/connectors/filewatch_state.json")
        )
        seen = _load_state(state_path)

        once = bool(kwargs.get("once", False)) or not bool(self.config.get("watch", False))
        max_iterations = int(kwargs.get("max_iterations", 0) or 0)

        iterations = 0
        new_files_total: List[str] = []

        while True:
            iterations += 1
            new_files: List[Path] = []
            for path in _iter_files(root, recursive=recursive, exts=exts):
                raw = str(path)
                if raw not in seen:
                    new_files.append(path)
                    seen.add(raw)

            if new_files:
                new_files_total.extend([str(path) for path in new_files])
                if dry_run or not pipeline_on_new:
                    for path in new_files:
                        print(f"[filewatch] new: {path}")
                else:
                    cmd = [sys.executable, str(ROOT / "scripts" / "run_chappie.py"), "--mode", "llm-pipeline"]
                    for path in new_files:
                        cmd.extend(["--pipeline-source", str(path)])
                    for arg in pipeline_args:
                        if str(arg).strip():
                            cmd.append(str(arg))
                    print(f"[filewatch] running pipeline for {len(new_files)} new files.")
                    subprocess.run(cmd, check=False)

            _save_state(state_path, seen)

            if once:
                break
            if max_iterations and iterations >= max_iterations:
                break
            time.sleep(interval)

        return ConnectorResult(
            connector=self.name,
            status="ok",
            message="dry_run" if dry_run else "completed",
            data={"new_files": new_files_total, "iterations": iterations},
        )
