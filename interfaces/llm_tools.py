from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from interfaces.tool_router import ToolRouter, ToolSpec
from memory.memory_manager import MemoryManager


def build_default_tool_router(
    *,
    source_root: Path,
    memory_manager: Optional[MemoryManager] = None,
    pipeline_root: Optional[Path] = None,
    artifacts_root: Optional[Path] = None,
    include_tools: Optional[List[str]] = None,
) -> ToolRouter:
    router = ToolRouter()
    specs = _default_tool_specs(
        source_root=source_root,
        memory_manager=memory_manager,
        pipeline_root=pipeline_root,
        artifacts_root=artifacts_root,
    )
    allow = {name for name in include_tools or []}
    for spec in specs:
        if allow and spec.name not in allow:
            continue
        router.register(spec)
    return router


def _default_tool_specs(
    *,
    source_root: Path,
    memory_manager: Optional[MemoryManager],
    pipeline_root: Optional[Path],
    artifacts_root: Optional[Path],
) -> List[ToolSpec]:
    source_root = source_root.resolve()
    pipeline_root = (pipeline_root or Path("storage") / "pipelines").resolve()
    artifacts_root = (artifacts_root or Path("storage") / "artifacts").resolve()

    return [
        ToolSpec(
            name="project.module_map",
            description="List project modules and their files.",
            parameters={
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "Optional module name or path prefix to filter.",
                    },
                    "include_files": {
                        "type": "boolean",
                        "description": "Include file lists in the response.",
                        "default": True,
                    },
                },
            },
            handler=lambda args: _tool_project_module_map(
                args,
                source_root=source_root,
            ),
            returns="List of modules with summaries and file lists.",
        ),
        ToolSpec(
            name="project.read_file",
            description="Read a small text file inside the project root.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to the file."},
                    "max_bytes": {
                        "type": "integer",
                        "description": "Maximum bytes to read.",
                        "default": 4096,
                    },
                },
                "required": ["path"],
            },
            handler=lambda args: _tool_project_read_file(
                args,
                source_root=source_root,
            ),
            returns="File metadata and content (truncated if needed).",
        ),
        ToolSpec(
            name="memory.search",
            description="Search memory records for a query.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query."},
                    "limit": {
                        "type": "integer",
                        "description": "Maximum results to return.",
                        "default": 5,
                    },
                    "levels": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional memory levels: stm, mtm, ltm.",
                    },
                    "min_score": {
                        "type": "number",
                        "description": "Minimum token overlap score.",
                        "default": 0.1,
                    },
                },
                "required": ["query"],
            },
            handler=lambda args: _tool_memory_search(args, memory_manager=memory_manager),
            returns="Ranked memory snippets with metadata.",
        ),
        ToolSpec(
            name="artifacts.list",
            description="List workflow artifacts and versions saved on disk.",
            parameters={
                "type": "object",
                "properties": {
                    "workflow_id": {
                        "type": "string",
                        "description": "Filter by workflow id.",
                    },
                    "artifact_type": {
                        "type": "string",
                        "description": "Filter by artifact type.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum entries to return.",
                        "default": 10,
                    },
                },
            },
            handler=lambda args: _tool_artifacts_list(
                args,
                artifacts_root=artifacts_root,
            ),
            returns="Artifact entries and version metadata.",
        ),
        ToolSpec(
            name="pipelines.latest_summary",
            description="Fetch the latest pipeline summary JSON.",
            parameters={
                "type": "object",
                "properties": {
                    "run_id": {
                        "type": "string",
                        "description": "Optional pipeline run id to fetch.",
                    },
                },
            },
            handler=lambda args: _tool_pipeline_summary(args, pipeline_root=pipeline_root),
            returns="Latest pipeline_summary.json payload or error.",
        ),
    ]


def _tool_project_module_map(args: Dict[str, Any], *, source_root: Path) -> List[Dict[str, Any]]:
    target = str(args.get("target") or "").strip()
    include_files = args.get("include_files", True)
    module_map = _collect_module_map(source_root)
    selected = _select_module_map(module_map, target)
    if include_files:
        return selected
    return [{"name": item["name"], "summary": item["summary"]} for item in selected]


def _tool_project_read_file(args: Dict[str, Any], *, source_root: Path) -> Dict[str, Any]:
    raw_path = str(args.get("path") or "").strip()
    max_bytes = int(args.get("max_bytes", 4096) or 0)
    if not raw_path:
        return {"error": "path is required"}
    path = _resolve_path(raw_path, source_root=source_root)
    if path is None:
        return {"error": "path is outside project root"}
    if not path.exists() or not path.is_file():
        return {"error": f"file not found: {raw_path}"}
    text, truncated, extracted = _read_project_file(path, max_bytes=max_bytes)
    if text is None:
        return {"error": f"unable to read file: {path.name}"}
    return {
        "path": str(path),
        "bytes": len(text.encode("utf-8", errors="ignore")) if text is not None else 0,
        "truncated": truncated,
        "content": text,
        "extracted": extracted,
    }


def _read_project_file(path: Path, *, max_bytes: int) -> tuple[Optional[str], bool, str]:
    if path.suffix.lower() == ".pdf":
        text = _extract_pdf_text(path)
        if text is None:
            return None, False, "pdf"
        truncated = False
        if max_bytes > 0:
            encoded = text.encode("utf-8", errors="ignore")
            if len(encoded) > max_bytes:
                text = encoded[:max_bytes].decode("utf-8", errors="ignore")
                truncated = True
        return text, truncated, "pdf"

    data = path.read_bytes()
    truncated = False
    if max_bytes > 0 and len(data) > max_bytes:
        data = data[:max_bytes]
        truncated = True
    try:
        text = data.decode("utf-8")
    except Exception:
        text = data.decode("utf-8", errors="replace")
    return text, truncated, "raw"


def _extract_pdf_text(path: Path) -> Optional[str]:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return None
    try:
        result = subprocess.run(
            [pdftotext, "-layout", "-enc", "UTF-8", str(path), "-"],
            check=False,
            capture_output=True,
            text=True,
        )
    except Exception:
        return None
    if result.returncode != 0:
        return None
    text = (result.stdout or "").strip()
    return text or None


def _tool_memory_search(args: Dict[str, Any], *, memory_manager: Optional[MemoryManager]) -> Any:
    if memory_manager is None:
        return {"error": "memory manager not configured"}
    query = str(args.get("query") or "").strip()
    if not query:
        return {"error": "query is required"}
    limit = int(args.get("limit", 5) or 5)
    levels = args.get("levels")
    if levels is not None and not isinstance(levels, list):
        return {"error": "levels must be a list"}
    min_score = float(args.get("min_score", 0.1))
    return memory_manager.search(
        query,
        limit=limit,
        levels=[str(level) for level in levels] if levels else None,
        min_score=min_score,
    )


def _tool_artifacts_list(args: Dict[str, Any], *, artifacts_root: Path) -> Dict[str, Any]:
    workflow_id = str(args.get("workflow_id") or "").strip()
    artifact_type = str(args.get("artifact_type") or "").strip()
    limit = int(args.get("limit", 10) or 10)

    versions_path = artifacts_root / "workflow_versions.json"
    if versions_path.exists():
        try:
            payload = json.loads(versions_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return {"error": f"failed to read workflow_versions.json: {exc}"}
        entries = payload.get("entries") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            return {"error": "workflow_versions.json has unexpected format"}
        filtered = []
        for entry in entries:
            if workflow_id and entry.get("workflow_id") != workflow_id:
                continue
            if artifact_type and entry.get("artifact_type") != artifact_type:
                continue
            filtered.append(entry)
        if limit > 0:
            filtered = filtered[-limit:]
        return {"source": "workflow_versions.json", "entries": filtered}

    if not artifacts_root.exists():
        return {"entries": [], "note": "no artifacts found"}

    items = []
    for path in sorted(artifacts_root.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        item = {
            "path": str(path),
            "id": payload.get("id"),
            "type": payload.get("type"),
            "source": payload.get("source"),
            "created_at": payload.get("created_at"),
        }
        if artifact_type and item.get("type") != artifact_type:
            continue
        items.append(item)
    if limit > 0:
        items = items[-limit:]
    return {"source": "artifact_files", "entries": items}


def _tool_pipeline_summary(args: Dict[str, Any], *, pipeline_root: Path) -> Dict[str, Any]:
    run_id = str(args.get("run_id") or "").strip()
    if run_id:
        summary_path = pipeline_root / run_id / "pipeline_summary.json"
        if not summary_path.exists():
            return {"error": f"pipeline summary not found for run_id {run_id}"}
        try:
            return json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return {"error": f"failed to read pipeline summary: {exc}"}

    if not pipeline_root.exists():
        return {"error": "pipeline root not found"}
    summaries = list(pipeline_root.glob("*/pipeline_summary.json"))
    if not summaries:
        return {"error": "no pipeline summaries found"}
    latest = max(summaries, key=lambda path: path.stat().st_mtime)
    try:
        return json.loads(latest.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"error": f"failed to read pipeline summary: {exc}"}


def _collect_module_map(source_root: Path) -> List[Dict[str, Any]]:
    skip = {
        ".git",
        ".venv",
        ".pytest_cache",
        "__pycache__",
        "node_modules",
        "storage",
        "artifacts",
        "chappie_core.egg-info",
    }
    module_dirs = []
    for entry in source_root.iterdir():
        if not entry.is_dir():
            continue
        if entry.name in skip:
            continue
        if any(entry.glob("*.py")) or (entry / "__init__.py").exists():
            module_dirs.append(entry)

    def list_files(module_dir: Path) -> List[str]:
        files = sorted(module_dir.glob("*.py"))
        return [str(path) for path in files]

    summaries = {
        "chappie_core": "Core configuration, constraints, lifecycle, profiles, logging, and orchestration.",
        "memory": "Layered memory system with STM, MTM, LTM and persistence helpers.",
        "reasoning": "Deterministic planning, decomposition, verification, A/B comparison, and RKC scoring.",
        "interfaces": "External boundaries for CLI, LLM, STT, and TTS adapters and factories.",
        "workflows": "Workflow framework plus RKC curation and data pipeline orchestration.",
        "artifacts": "Artifact models, persistence helpers, and version tracking utilities.",
        "scripts": "Entry points and operational tools for running modes and utilities.",
        "tests": "Pytest coverage for constraints, memory, reasoning, and workflows.",
    }

    module_map = []
    for module_dir in sorted(module_dirs, key=lambda p: p.name):
        module_map.append(
            {
                "name": module_dir.name,
                "files": list_files(module_dir),
                "summary": summaries.get(module_dir.name, "Project module."),
            }
        )
    return module_map


def _select_module_map(module_map: List[Dict[str, Any]], target: str) -> List[Dict[str, Any]]:
    if not target:
        return module_map
    normalized = target.strip().strip("/").split("/")[0]
    if not normalized or normalized in {".", "./"}:
        return module_map
    return [module for module in module_map if module["name"] == normalized]


def _resolve_path(raw_path: str, *, source_root: Path) -> Optional[Path]:
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = (source_root / path).resolve()
    else:
        path = path.resolve()
    if _is_within(path, source_root):
        return path
    return None


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
