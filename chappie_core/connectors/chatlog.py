from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterable, List, Optional, Set

from chappie_core.connectors.base import ConnectorBase, ConnectorResult
from chappie_core.connectors.registry import register_connector

ROOT = Path(__file__).resolve().parents[2]


def _safe_output_name(value: str) -> str:
    raw = value or "chatlog"
    stem = Path(raw).stem or raw
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_"}) else "_" for ch in stem).strip("_")
    if not safe:
        safe = "chatlog"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{safe}_{digest}.jsonl"


def _iter_inputs(inputs: Iterable[str], allowed_exts: Set[str]) -> Iterable[Path]:
    for raw in inputs:
        path = Path(raw).expanduser()
        if path.is_file():
            yield path
            continue
        if not path.is_dir():
            continue
        for child in path.rglob("*"):
            if child.is_file() and child.suffix.lower() in allowed_exts:
                yield child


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
class ChatlogConnector(ConnectorBase):
    name = "chatlog"
    description = "Convert chat logs into teaching units JSONL."

    def run(self, *, dry_run: bool, **kwargs: Any) -> ConnectorResult:
        inputs = self.config.get("inputs") or []
        if isinstance(inputs, str):
            inputs = [inputs]
        if not inputs:
            return ConnectorResult(
                connector=self.name,
                status="error",
                message="Missing inputs in connector config.",
            )

        output_dir = Path(
            str(self.config.get("output_dir") or "storage/chatlog_units")
        ).expanduser()
        output_dir.mkdir(parents=True, exist_ok=True)

        allowed_exts = self.config.get("extensions") or [".txt", ".md", ".json", ".jsonl"]
        allow_set = {f".{str(ext).lstrip('.')}".lower() for ext in allowed_exts}

        state_path = Path(
            str(self.config.get("state_path") or "storage/connectors/chatlog_state.json")
        )
        seen = _load_state(state_path)

        once = bool(kwargs.get("once", False)) or not bool(self.config.get("watch", False))
        max_iterations = int(kwargs.get("max_iterations", 0) or 0)
        interval = float(self.config.get("interval", 10.0) or 10.0)

        iterations = 0
        processed: List[str] = []

        while True:
            iterations += 1
            new_files: List[Path] = []
            for path in _iter_inputs(inputs, allow_set):
                raw = str(path)
                if raw not in seen:
                    new_files.append(path)
                    seen.add(raw)

            for path in new_files:
                output_path = output_dir / _safe_output_name(str(path))
                cmd = [
                    sys.executable,
                    str(ROOT / "scripts" / "chatlog_to_units.py"),
                    "--input",
                    str(path),
                    "--output",
                    str(output_path),
                ]
                fmt = str(self.config.get("format") or "").strip().lower()
                if fmt in {"auto", "role-prefix", "json"}:
                    cmd.extend(["--format", fmt])
                if self.config.get("include_system"):
                    cmd.append("--include-system")
                system_mode = str(self.config.get("system_mode") or "").strip().lower()
                if system_mode in {"prepend_instruction", "prepend_input"}:
                    cmd.extend(["--system-mode", system_mode])
                for key, flag in [
                    ("min_user_chars", "--min-user-chars"),
                    ("min_assistant_chars", "--min-assistant-chars"),
                    ("max_units", "--max-units"),
                ]:
                    value = self.config.get(key)
                    if isinstance(value, int) and value >= 0:
                        cmd.extend([flag, str(value)])

                if dry_run:
                    print(f"[chatlog] dry-run: {' '.join(cmd)}")
                else:
                    subprocess.run(cmd, check=False)
                processed.append(str(path))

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
            data={"processed": processed, "iterations": iterations},
        )
