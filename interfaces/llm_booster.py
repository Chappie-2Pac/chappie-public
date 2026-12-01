from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

from chappie_core.access_guard import ensure_access_guard
from chappie_core.access_guard_ca import build_usage_callback
from chappie_core.network_policy import load_network_policy, open_network_url
from chappie_core.settings_store import (
    normalize_language,
    resolve_reasoning_max_tokens,
    resolve_reasoning_mode,
)
from interfaces.llm_interface import LLMInterface
from interfaces.llm_tools import build_default_tool_router
from interfaces.prompt_templates import boost_plan_system, boost_response_system
from memory.memory_manager import MemoryManager


FRESHNESS_KEYWORDS = {
    "install",
    "download",
    "latest",
    "version",
    "update",
    "upgrade",
    "release",
    "deprecated",
    "pip",
    "npm",
    "apt",
    "brew",
    "cuda",
    "driver",
    "nvidia",
    "api",
    "cli",
    "docker",
    "kubernetes",
}

COMMAND_PROFILES = {
    "python": ["--version"],
    "pip": ["--version"],
    "git": ["--version"],
    "node": ["--version"],
    "npm": ["--version"],
    "docker": ["--version"],
    "kubectl": ["version", "--client", "--short"],
    "apt": ["--version"],
    "dnf": ["--version"],
    "pacman": ["--version"],
    "brew": ["--version"],
    "snap": ["--version"],
    "nvidia-smi": ["--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
    "uv": ["--version"],
    "poetry": ["--version"],
    "pipx": ["--version"],
    "conda": ["--version"],
    "mamba": ["--version"],
    "micromamba": ["--version"],
    "rustc": ["--version"],
    "cargo": ["--version"],
    "go": ["version"],
    "java": ["-version"],
    "javac": ["-version"],
}

COMMAND_KEYWORDS = {
    "python": ["python", "pip", "pipx", "poetry", "uv"],
    "pip": ["pip", "pipx"],
    "poetry": ["poetry"],
    "uv": ["uv"],
    "node": ["node", "npm"],
    "npm": ["npm"],
    "docker": ["docker"],
    "kubernetes": ["kubectl"],
    "kubectl": ["kubectl"],
    "gpu": ["nvidia-smi"],
    "cuda": ["nvidia-smi"],
    "nvidia": ["nvidia-smi"],
    "conda": ["conda", "mamba", "micromamba"],
    "mamba": ["mamba", "micromamba"],
    "rust": ["rustc", "cargo"],
    "cargo": ["cargo"],
    "go": ["go"],
    "java": ["java", "javac"],
}

PACKAGE_KEYWORDS = {
    "pip",
    "python",
    "package",
    "packages",
    "module",
    "library",
    "requirements",
}

GIT_KEYWORDS = {
    "git",
    "commit",
    "branch",
    "repo",
    "repository",
}

SYSTEM_KEYWORDS = {
    "install",
    "setup",
    "driver",
    "cuda",
    "gpu",
    "nvidia",
    "linux",
    "windows",
    "mac",
    "version",
    "update",
}

PROJECT_KEYWORDS = {
    "project",
    "projekt",
    "module",
    "modules",
    "code",
    "repo",
    "repository",
    "chappie",
}

ENV_KEYS = [
    "PATH",
    "VIRTUAL_ENV",
    "CONDA_DEFAULT_ENV",
    "CONDA_PREFIX",
    "PYTHONPATH",
    "CUDA_HOME",
    "CUDA_PATH",
    "LD_LIBRARY_PATH",
    "PIP_INDEX_URL",
    "PIP_EXTRA_INDEX_URL",
]

PROJECT_FILE_HINTS = {
    "requirements.txt": {"requirements", "dependency", "dependencies", "pip"},
    "pyproject.toml": {"pyproject", "poetry", "dependency", "dependencies"},
    "package.json": {"node", "npm", "package.json", "dependency", "dependencies"},
    "environment.yml": {"conda", "environment.yml", "dependency"},
    "Dockerfile": {"docker", "container"},
    ".python-version": {"python", "version"},
}



def run_booster(
    prompt: str,
    *,
    llm: Optional[LLMInterface],
    settings: Dict[str, Any],
    source_root: Path,
    memory_manager: Optional[MemoryManager] = None,
    language: str = "de",
) -> Dict[str, Any]:
    thinking_mode = resolve_reasoning_mode(settings, "boost")
    max_thinking_tokens = resolve_reasoning_max_tokens(settings, thinking_mode)
    plan = build_boost_plan(
        prompt,
        llm=llm,
        language=language,
        thinking_mode=thinking_mode,
        max_thinking_tokens=max_thinking_tokens,
    )
    context, warnings = collect_boost_context(
        prompt,
        plan,
        settings=settings,
        source_root=source_root,
        memory_manager=memory_manager,
    )
    response = build_boost_response(
        prompt,
        plan,
        context,
        warnings=warnings,
        llm=llm,
        language=language,
        thinking_mode=thinking_mode,
        max_thinking_tokens=max_thinking_tokens,
    )
    return response


def build_boost_plan(
    prompt: str,
    *,
    llm: Optional[LLMInterface],
    language: str = "de",
    thinking_mode: str = "fast",
    max_thinking_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    normalized = normalize_language(language)
    if llm is None:
        return _heuristic_plan(prompt)

    system = boost_plan_system(language=normalized)

    plan_prompt = f"{system}\n\nUser prompt:\n{prompt}\n"
    raw = llm.generate(
        plan_prompt,
        thinking_mode=thinking_mode,
        max_thinking_tokens=max_thinking_tokens,
        temperature=0.1,
    )
    payload = _extract_json(raw)
    if not isinstance(payload, dict):
        return _heuristic_plan(prompt)
    return _normalize_plan(payload, fallback_prompt=prompt)


def collect_boost_context(
    prompt: str,
    plan: Dict[str, Any],
    *,
    settings: Dict[str, Any],
    source_root: Path,
    memory_manager: Optional[MemoryManager] = None,
) -> tuple[List[Dict[str, Any]], List[str]]:
    context: List[Dict[str, Any]] = []
    warnings: List[str] = []

    if settings.get("booster_enable_memory", True) and memory_manager:
        query = plan.get("memory_query") or prompt
        if isinstance(query, str) and query.strip():
            results = memory_manager.search(query, limit=5)
            context.append({"kind": "memory", "query": query, "results": results})

    if settings.get("booster_enable_system", True) and _should_include_system(prompt):
        context.append({"kind": "system", "info": _collect_system_info()})
        context.append({"kind": "environment", "variables": _collect_env_info()})

    if settings.get("booster_enable_commands", True) and _should_include_commands(prompt):
        timeout = int(settings.get("booster_command_timeout_seconds", 4) or 4)
        max_chars = int(settings.get("booster_command_max_output_chars", 1000) or 1000)
        commands = _select_command_profiles(prompt)
        if commands:
            context.append(
                {
                    "kind": "command_versions",
                    "versions": _collect_command_versions(
                        commands,
                        timeout=timeout,
                        max_chars=max_chars,
                    ),
                }
            )

    if settings.get("booster_enable_git", True) and _should_include_git(prompt, source_root):
        git_info = _collect_git_info(source_root)
        if git_info:
            context.append({"kind": "git", "info": git_info})

    if settings.get("booster_enable_python_packages", False) and _should_include_packages(prompt):
        context.append({"kind": "python_packages", "packages": _collect_python_packages(prompt)})

    router = build_default_tool_router(
        source_root=source_root,
        memory_manager=memory_manager,
        artifacts_root=Path("storage") / "artifacts",
    )

    if settings.get("booster_enable_project_files", True):
        if _should_include_project(prompt):
            module_map = router.call("project.module_map", {"include_files": False})
            context.append({"kind": "module_map", "modules": module_map})
        file_candidates: List[str] = []
        file_candidates.extend(_resolve_prompt_files(prompt, source_root))
        file_candidates.extend(_select_project_files(prompt, source_root))
        project_files = plan.get("project_files") or []
        if isinstance(project_files, list):
            for path in project_files:
                if isinstance(path, str):
                    resolved = _resolve_prompt_file(path, source_root)
                    if resolved:
                        file_candidates.append(resolved)
        for path in _dedupe_paths(file_candidates)[:8]:
            content = router.call("project.read_file", {"path": path, "max_bytes": 4000})
            context.append({"kind": "file", "path": path, "content": content})

    if settings.get("booster_enable_artifacts", True):
        artifact_type = plan.get("artifact_type")
        if artifact_type:
            listing = router.call(
                "artifacts.list",
                {"artifact_type": artifact_type, "limit": 5},
            )
            context.append({"kind": "artifacts", "filter": artifact_type, "entries": listing})

    needs_fresh = bool(plan.get("needs_fresh_data"))
    if needs_fresh and settings.get("booster_enable_web", False):
        provider = (settings.get("search_provider") or "none").lower()
        if provider == "none" and settings.get("searx_url"):
            provider = "searxng"
        queries = plan.get("search_queries") or []
        if isinstance(queries, list):
            queries = [str(item) for item in queries if str(item).strip()]
        if provider == "searxng" and settings.get("searx_url"):
            try:
                ensure_access_guard(settings=settings, internet_enabled=True)
            except Exception as exc:
                warnings.append(f"Access Guard blocked web search: {exc}")
                return context, warnings
            cert_id = os.environ.get("CHAPPIE_ACCESS_CERT")
            usage_callback = build_usage_callback(settings, cert_id)
            policy = load_network_policy(settings, usage_callback=usage_callback)
            base_url = str(settings.get("searx_url"))
            sanitized, reason = policy.check_url(
                base_url,
                context="llm_booster",
                action="network.search",
            )
            if not sanitized:
                warnings.append(f"Network policy blocked web search: {reason}")
            else:
                try:
                    results = _search_searxng(
                        sanitized,
                        queries or [prompt],
                        limit=int(settings.get("search_max_results", 5)),
                        policy=policy,
                    )
                    context.append(
                        {"kind": "web_search", "provider": "searxng", "results": results}
                    )
                except Exception as exc:
                    warnings.append(f"Web search failed: {exc}")
        else:
            warnings.append("Freshness needed, but no web search configured.")
    elif needs_fresh:
        warnings.append("Freshness needed, but booster web search is disabled.")

    if settings.get("booster_enable_rkc_artifacts", True):
        rkc_reports = _collect_rkc_artifacts(
            Path("storage") / "artifacts",
            limit=int(settings.get("booster_rkc_artifact_limit", 3) or 3),
            result_limit=int(settings.get("booster_rkc_result_limit", 5) or 5),
        )
        if rkc_reports:
            context.append({"kind": "rkc", "reports": rkc_reports})

    return context, warnings


def build_boost_response(
    prompt: str,
    plan: Dict[str, Any],
    context: List[Dict[str, Any]],
    *,
    warnings: List[str],
    llm: Optional[LLMInterface],
    language: str = "de",
    thinking_mode: str = "fast",
    max_thinking_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    context_text = _format_context(context, max_chars=6000)
    normalized = normalize_language(language)

    if llm is not None:
        system = boost_response_system(language=normalized)
        response = llm.generate(
            f"{system}\n\nContext:\n{context_text}\n\nUser prompt:\n{prompt}\n",
            thinking_mode=thinking_mode,
            max_thinking_tokens=max_thinking_tokens,
            temperature=0.2,
        )
        payload = _extract_json(response)
        if isinstance(payload, dict):
            payload.setdefault("warnings", [])
            if warnings:
                payload["warnings"] = list(payload.get("warnings") or []) + warnings
            return {
                "prompt": prompt,
                "plan": plan,
                "context": context,
                "boosted": payload,
            }

    boosted_prompt = (
        "Use the context below to answer. "
        "If context is insufficient, say so and ask for missing details.\n\n"
        f"Context:\n{context_text}\n\nQuestion:\n{prompt}\n"
    )
    return {
        "prompt": prompt,
        "plan": plan,
        "context": context,
        "boosted": {
            "boosted_prompt": boosted_prompt,
            "assumptions": [],
            "missing_info": [],
            "warnings": warnings,
        },
    }


def _heuristic_plan(prompt: str) -> Dict[str, Any]:
    lowered = prompt.lower()
    needs_fresh = any(keyword in lowered for keyword in FRESHNESS_KEYWORDS)
    search_queries = []
    if needs_fresh:
        search_queries.append(_truncate(prompt.strip(), 120))

    project_files: List[str] = []
    if any(word in lowered for word in ["chappie", "workflow", "module", "code", "projekt", "project"]):
        project_files = ["README.md", "BENUTZER_DOKUMENTATION.md"]

    return {
        "needs_fresh_data": needs_fresh,
        "search_queries": search_queries,
        "memory_query": prompt.strip(),
        "project_files": project_files,
        "artifact_type": None,
        "notes": [],
        "warnings": [],
    }


def _normalize_plan(payload: Dict[str, Any], *, fallback_prompt: str) -> Dict[str, Any]:
    return {
        "needs_fresh_data": bool(payload.get("needs_fresh_data")),
        "search_queries": _ensure_list(payload.get("search_queries")),
        "memory_query": _ensure_str(payload.get("memory_query"), fallback_prompt),
        "project_files": _ensure_list(payload.get("project_files")),
        "artifact_type": payload.get("artifact_type") or None,
        "notes": _ensure_list(payload.get("notes")),
        "warnings": _ensure_list(payload.get("warnings")),
    }


def _ensure_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str):
        return [value] if value.strip() else []
    return []


def _ensure_str(value: Any, fallback: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return fallback


def _format_context(items: List[Dict[str, Any]], *, max_chars: int = 6000) -> str:
    lines: List[str] = []
    for item in items:
        kind = item.get("kind", "context")
        lines.append(f"[{kind}]")
        lines.append(json.dumps(item, ensure_ascii=False, indent=2))
        lines.append("")
    payload = "\n".join(lines).strip()
    if max_chars > 0 and len(payload) > max_chars:
        return payload[:max_chars].rstrip() + "..."
    return payload


def _should_include_system(prompt: str) -> bool:
    lowered = prompt.lower()
    return any(keyword in lowered for keyword in SYSTEM_KEYWORDS)


def _should_include_commands(prompt: str) -> bool:
    lowered = prompt.lower()
    return any(keyword in lowered for keyword in SYSTEM_KEYWORDS) or any(
        keyword in lowered for keyword in FRESHNESS_KEYWORDS
    )


def _should_include_packages(prompt: str) -> bool:
    lowered = prompt.lower()
    return any(keyword in lowered for keyword in PACKAGE_KEYWORDS)


def _should_include_git(prompt: str, source_root: Path) -> bool:
    lowered = prompt.lower()
    if any(keyword in lowered for keyword in GIT_KEYWORDS):
        return True
    return (source_root / ".git").exists()


def _should_include_project(prompt: str) -> bool:
    lowered = prompt.lower()
    return any(keyword in lowered for keyword in PROJECT_KEYWORDS)


def _collect_rkc_artifacts(
    artifact_root: Path,
    *,
    limit: int = 3,
    result_limit: int = 5,
) -> List[Dict[str, Any]]:
    if not artifact_root.exists():
        return []
    files = sorted(
        artifact_root.glob("rkc_curation_report_*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    reports = []
    for path in files[: max(0, limit)]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        content = payload.get("content") if isinstance(payload, dict) else None
        if not isinstance(content, dict):
            continue
        summary = content.get("summary")
        results = content.get("results", [])
        trimmed = []
        if isinstance(results, list):
            for item in results[: max(0, result_limit)]:
                if not isinstance(item, dict):
                    continue
                trimmed.append(
                    {
                        "unit_id": item.get("unit_id"),
                        "decision": item.get("decision"),
                        "stored": item.get("stored"),
                        "metadata": item.get("metadata", {}),
                    }
                )
        reports.append(
            {
                "path": str(path),
                "created_at": payload.get("created_at") if isinstance(payload, dict) else None,
                "source": payload.get("source") if isinstance(payload, dict) else None,
                "summary": summary,
                "results": trimmed,
            }
        )
    return reports


def _collect_system_info() -> Dict[str, Any]:
    os_release = {}
    os_release_path = Path("/etc/os-release")
    if os_release_path.exists():
        try:
            for line in os_release_path.read_text(encoding="utf-8").splitlines():
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                os_release[key.strip()] = value.strip().strip('"')
        except Exception:
            os_release = {}
    return {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "platform": platform.platform(),
        "python_version": sys.version.split()[0],
        "executable": sys.executable,
        "cwd": os.getcwd(),
        "os_release": os_release,
        "cpu_count": os.cpu_count(),
        "memory_gb": _read_memory_gb(),
        "disk": _disk_usage(os.getcwd()),
    }


def _collect_env_info() -> Dict[str, str]:
    payload: Dict[str, str] = {}
    for key in ENV_KEYS:
        value = os.environ.get(key)
        if not value:
            continue
        payload[key] = _truncate(value, 200)
    return payload


def _collect_command_versions(
    commands: List[str],
    *,
    timeout: int,
    max_chars: int,
) -> List[Dict[str, Any]]:
    results = []
    for command in commands:
        args = COMMAND_PROFILES.get(command)
        if not args:
            continue
        if shutil.which(command) is None:
            continue
        output = _run_command([command] + list(args), timeout=timeout, max_chars=max_chars)
        if output:
            results.append({"command": command, "output": output})
    return results


def _run_command(command: List[str], *, timeout: int, max_chars: int) -> str:
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except Exception:
        return ""
    output = (completed.stdout or completed.stderr or "").strip()
    if max_chars > 0 and len(output) > max_chars:
        output = output[:max_chars].rstrip() + "..."
    return output


def _select_command_profiles(prompt: str) -> List[str]:
    lowered = prompt.lower()
    selected: List[str] = []
    for keyword, commands in COMMAND_KEYWORDS.items():
        if keyword in lowered:
            for command in commands:
                if command not in selected:
                    selected.append(command)
    if not selected and any(keyword in lowered for keyword in FRESHNESS_KEYWORDS):
        for command in ["python", "pip", "git"]:
            if command not in selected:
                selected.append(command)
    return selected


def _collect_git_info(source_root: Path) -> Dict[str, Any]:
    if shutil.which("git") is None:
        return {}
    if not (source_root / ".git").exists():
        return {}
    branch = _run_command(["git", "rev-parse", "--abbrev-ref", "HEAD"], timeout=2, max_chars=200)
    commit = _run_command(["git", "rev-parse", "HEAD"], timeout=2, max_chars=200)
    status = _run_command(["git", "status", "--porcelain"], timeout=2, max_chars=500)
    remotes = _run_command(["git", "remote", "-v"], timeout=2, max_chars=500)
    return {
        "branch": branch,
        "commit": commit,
        "dirty": bool(status.strip()),
        "remotes": remotes,
    }


def _collect_python_packages(prompt: str) -> List[Dict[str, Any]]:
    try:
        from importlib import metadata
    except Exception:
        return []
    candidates = _extract_package_candidates(prompt)
    packages = []
    for name in candidates[:10]:
        try:
            version = metadata.version(name)
        except Exception:
            continue
        packages.append({"name": name, "version": version})
    return packages


def _extract_package_candidates(prompt: str) -> List[str]:
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9_\\-]{2,}", prompt.lower())
    deduped = []
    for token in tokens:
        if token in deduped:
            continue
        deduped.append(token)
    return deduped


def _select_project_files(prompt: str, source_root: Path) -> List[str]:
    lowered = prompt.lower()
    candidates = []
    for filename, keywords in PROJECT_FILE_HINTS.items():
        if any(keyword in lowered for keyword in keywords):
            path = source_root / filename
            if path.exists():
                candidates.append(str(path.relative_to(source_root)))
    return candidates[:5]


def _resolve_prompt_files(prompt: str, source_root: Path) -> List[str]:
    files = []
    for token in _extract_prompt_files(prompt):
        resolved = _resolve_prompt_file(token, source_root)
        if resolved:
            files.append(resolved)
    return files


def _extract_prompt_files(prompt: str) -> List[str]:
    if not prompt:
        return []
    pattern = re.compile(
        r"([A-Za-z0-9_./\\-]+\.(?:pdf|txt|md|rst|jsonl|json|ya?ml|csv|tsv|toml|log))",
        re.IGNORECASE,
    )
    raw = pattern.findall(prompt)
    cleaned = []
    for item in raw:
        candidate = item.strip().strip(".,;:()[]{}<>\"'")
        if not candidate:
            continue
        cleaned.append(candidate)
    return cleaned


def _resolve_prompt_file(candidate: str, source_root: Path) -> Optional[str]:
    if not candidate:
        return None
    source_root = source_root.resolve()
    path = Path(candidate)
    if path.is_absolute():
        try:
            relative = path.resolve().relative_to(source_root)
        except Exception:
            return None
        target = source_root / relative
        if target.exists():
            return str(relative)
    else:
        direct = (source_root / candidate).resolve()
        try:
            direct.relative_to(source_root)
        except Exception:
            return None
        if direct.exists():
            return str(direct.relative_to(source_root))
    name = path.name
    if not name:
        return None
    for match in source_root.rglob(name):
        if match.is_file():
            try:
                return str(match.relative_to(source_root))
            except Exception:
                continue
    lowered = name.lower()
    for match in source_root.rglob("*"):
        if not match.is_file():
            continue
        if match.name.lower() == lowered:
            try:
                return str(match.relative_to(source_root))
            except Exception:
                continue
    return None


def _dedupe_paths(paths: List[str]) -> List[str]:
    seen = set()
    ordered = []
    for item in paths:
        if not item:
            continue
        if item in seen:
            continue
        seen.add(item)
        ordered.append(item)
    return ordered


def _disk_usage(path: str) -> Dict[str, float]:
    usage = shutil.disk_usage(path)
    return {
        "total_gb": round(usage.total / (1024 ** 3), 2),
        "used_gb": round(usage.used / (1024 ** 3), 2),
        "free_gb": round(usage.free / (1024 ** 3), 2),
    }


def _read_memory_gb() -> Optional[float]:
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        kb = int(parts[1])
                        return round(kb / (1024 ** 2), 2)
        except Exception:
            return None
    return None

def _search_searxng(
    base_url: str,
    terms: List[str],
    *,
    limit: int = 5,
    policy=None,
) -> List[Dict[str, Any]]:
    if policy is None:
        raise ValueError("Network policy is required for booster web search.")
    results: List[Dict[str, Any]] = []
    base = base_url.rstrip("/")
    for term in terms:
        query = urllib.parse.urlencode({"q": term, "format": "json"})
        url = f"{base}/search?{query}"
        safe_url, reason = policy.check_url(
            url,
            context="llm_booster",
            action="network.search",
        )
        if not safe_url:
            raise RuntimeError(f"Network policy blocked booster web search: {reason}")
        with open_network_url(safe_url, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        for item in payload.get("results", [])[: max(1, limit)]:
            result_url = item.get("url")
            if result_url:
                result_url, _ = policy.check_url(
                    str(result_url),
                    context="llm_booster_result",
                    action="network.search",
                )
            if not result_url:
                continue
            results.append(
                {
                    "query": term,
                    "title": item.get("title"),
                    "url": result_url,
                    "content": item.get("content"),
                    "engine": item.get("engine"),
                    "score": item.get("score"),
                }
            )
    return results


def _extract_json(text: str) -> Optional[Dict[str, Any]]:
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        pass
    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except Exception:
        return None


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."
