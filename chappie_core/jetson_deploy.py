from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


DEFAULT_EXCLUDES = [
    ".git",
    ".venv",
    "__pycache__",
    "storage/",
    "custom-llm-lab/data_curator/venv/",
    "custom-llm-lab/.venv/",
    "unsloth_compiled_cache/",
    "Papierkorb/",
]

DEFAULT_STORAGE_FILES = [
    "storage/settings.json",
    "storage/config.json",
    "storage/config.llm.provider",
]

DEFAULT_STORAGE_DIRS = [
    "storage/llm",
    "storage/voice_profiles",
    "storage/tessdata",
]


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


@dataclass
class JetsonDeploySpec:
    host: str
    user: str
    port: int = 22
    source_root: Path = Path(".")
    target_root: str = "/home/chappie/chappie"
    transport: str = "ssh"
    mode: str = "deploy"
    dry_run: bool = True
    sync_storage: bool = True
    sync_llm: bool = True
    sync_models: bool = False
    excludes: List[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDES))
    extra_rsync_args: List[str] = field(default_factory=list)
    pull_units_dest: Path = Path("storage/inbox/jetson_units")
    pull_logs_dest: Path = Path("storage/inbox/jetson_logs")


@dataclass
class DeployTask:
    name: str
    description: str
    command: List[str]


@dataclass
class DeployPlan:
    spec: JetsonDeploySpec
    tasks: List[DeployTask]
    warnings: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=_now_iso)

    def as_dict(self) -> Dict[str, object]:
        return {
            "created_at": self.created_at,
            "spec": {
                "transport": self.spec.transport,
                "host": self.spec.host,
                "user": self.spec.user,
                "port": self.spec.port,
                "source_root": str(self.spec.source_root),
                "target_root": self.spec.target_root,
                "mode": self.spec.mode,
                "dry_run": self.spec.dry_run,
                "sync_storage": self.spec.sync_storage,
                "sync_llm": self.spec.sync_llm,
                "sync_models": self.spec.sync_models,
                "excludes": list(self.spec.excludes),
                "extra_rsync_args": list(self.spec.extra_rsync_args),
                "pull_units_dest": str(self.spec.pull_units_dest),
                "pull_logs_dest": str(self.spec.pull_logs_dest),
            },
            "warnings": list(self.warnings),
            "tasks": [
                {
                    "name": task.name,
                    "description": task.description,
                    "command": " ".join(task.command),
                }
                for task in self.tasks
            ],
        }

    def render(self) -> str:
        transport = (self.spec.transport or "ssh").strip().lower()
        lines = [
            f"Jetson deploy plan ({self.spec.mode})",
            f"- transport: {transport}",
            f"- host: {self.spec.user}@{self.spec.host}:{self.spec.port}"
            if transport != "local"
            else "- host: local",
            f"- source: {self.spec.source_root}",
            f"- target: {self.spec.target_root}",
            f"- dry_run: {self.spec.dry_run}",
        ]
        if self.warnings:
            lines.append("- warnings:")
            for warning in self.warnings:
                lines.append(f"  - {warning}")
        for task in self.tasks:
            lines.append(f"* {task.name}: {task.description}")
            lines.append(f"  { ' '.join(task.command) }")
        return "\n".join(lines)


def build_deploy_plan(spec: JetsonDeploySpec) -> DeployPlan:
    warnings: List[str] = []
    transport = (spec.transport or "ssh").strip().lower()
    if transport not in {"ssh", "local"}:
        warnings.append(f"Unknown transport: {spec.transport}")
    if transport != "local":
        if not spec.host:
            warnings.append("Missing host (set --host or settings jetson_host).")
        if not spec.user:
            warnings.append("Missing user (set --user or settings jetson_user).")
    if transport == "local" and not spec.target_root:
        warnings.append("Missing target root for local transport.")
    if not shutil.which("rsync"):
        warnings.append("Missing rsync binary.")
    if transport != "local" and not shutil.which("ssh"):
        warnings.append("Missing ssh binary.")

    tasks: List[DeployTask] = []
    mode = (spec.mode or "deploy").strip().lower()

    if mode == "deploy":
        tasks.extend(_build_deploy_tasks(spec, warnings))
    elif mode == "pull-units":
        tasks.extend(_build_pull_units_tasks(spec))
    elif mode == "pull-logs":
        tasks.extend(_build_pull_logs_tasks(spec))
    else:
        warnings.append(f"Unknown deploy mode: {spec.mode}")

    return DeployPlan(spec=spec, tasks=tasks, warnings=warnings)


def _rsync_base(spec: JetsonDeploySpec) -> List[str]:
    args = ["rsync", "-a", "--partial"]
    if spec.dry_run:
        args.append("--dry-run")
    transport = (spec.transport or "ssh").strip().lower()
    if transport != "local":
        args += ["-e", f"ssh -p {spec.port}"]
    args += list(spec.extra_rsync_args)
    return args


def _target_path(spec: JetsonDeploySpec, suffix: str = "") -> str:
    base = spec.target_root.rstrip("/")
    if suffix:
        base = f"{base}/{suffix.lstrip('/')}"
    transport = (spec.transport or "ssh").strip().lower()
    if transport == "local":
        return base
    return f"{spec.user}@{spec.host}:{base}"


def _build_deploy_tasks(spec: JetsonDeploySpec, warnings: List[str]) -> List[DeployTask]:
    tasks: List[DeployTask] = []
    source = str(spec.source_root).rstrip("/") + "/"
    dest = _target_path(spec)

    code_cmd = _rsync_base(spec)
    for pattern in spec.excludes:
        code_cmd += ["--exclude", pattern]
    code_cmd += [source, dest]
    tasks.append(
        DeployTask(
            name="sync-code",
            description="Sync core repo (storage excluded; sync storage separately).",
            command=code_cmd,
        )
    )

    if spec.sync_storage:
        storage_files = _existing_paths(spec.source_root, DEFAULT_STORAGE_FILES, warnings)
        if storage_files:
            cmd = _rsync_base(spec) + ["--relative"] + storage_files + [dest + "/"]
            tasks.append(
                DeployTask(
                    name="sync-storage-core",
                    description="Sync settings/config files.",
                    command=cmd,
                )
            )
        if spec.sync_llm:
            storage_dirs = _existing_paths(spec.source_root, DEFAULT_STORAGE_DIRS, warnings)
            if storage_dirs:
                cmd = _rsync_base(spec) + ["--relative"] + storage_dirs + [dest + "/"]
                tasks.append(
                    DeployTask(
                        name="sync-storage-llm",
                        description="Sync LLM assets (knowledge base, tessdata, voice profiles).",
                        command=cmd,
                    )
                )
        if spec.sync_models:
            models_dir = _existing_paths(spec.source_root, ["storage/models"], warnings)
            if models_dir:
                cmd = _rsync_base(spec) + ["--relative"] + models_dir + [dest + "/"]
                tasks.append(
                    DeployTask(
                        name="sync-models",
                        description="Sync model files (optional, can be large).",
                        command=cmd,
                    )
                )

    return tasks


def _build_pull_units_tasks(spec: JetsonDeploySpec) -> List[DeployTask]:
    dest = spec.pull_units_dest
    dest.mkdir(parents=True, exist_ok=True)
    remote = _target_path(spec, "storage/pipelines/") + "/"
    cmd = _rsync_base(spec) + [
        "--include",
        "*/",
        "--include",
        "training_ready_units.jsonl",
        "--exclude",
        "*",
        remote,
        str(dest) + "/",
    ]
    return [
        DeployTask(
            name="pull-units",
            description="Pull training_ready_units.jsonl from Jetson pipelines.",
            command=cmd,
        )
    ]


def _build_pull_logs_tasks(spec: JetsonDeploySpec) -> List[DeployTask]:
    dest = spec.pull_logs_dest
    dest.mkdir(parents=True, exist_ok=True)
    remote = _target_path(spec, "storage/logs/") + "/"
    cmd = _rsync_base(spec) + [remote, str(dest) + "/"]
    return [
        DeployTask(
            name="pull-logs",
            description="Pull storage/logs from Jetson.",
            command=cmd,
        )
    ]


def _existing_paths(root: Path, paths: List[str], warnings: List[str]) -> List[str]:
    existing: List[str] = []
    for rel in paths:
        candidate = root / rel
        if candidate.exists():
            existing.append(str(candidate))
        else:
            warnings.append(f"Missing path: {rel}")
    return existing


def write_plan(plan: DeployPlan, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = plan.as_dict()
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
