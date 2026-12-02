#!/usr/bin/env python3
"""
Interactive builder for YAML workflows (TUI).
"""

from __future__ import annotations

import argparse
import json
import sys
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chappie Workflow Builder (TUI)")
    parser.add_argument(
        "--workflow-dir",
        default="workflows/examples",
        help="Directory with workflow YAML files (default: workflows/examples)",
    )
    parser.add_argument(
        "--workflow-path",
        action="append",
        help="Explicit workflow YAML path (repeatable)",
    )
    parser.add_argument(
        "--workflow-id",
        action="append",
        help="Filter by workflow id (repeatable)",
    )
    parser.add_argument(
        "--workflow-output-root",
        help="Override workflow storage.save_to root (relative or absolute)",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate workflows without execution",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Run selected workflows",
    )
    parser.add_argument(
        "--tui",
        action="store_true",
        help="Interactive TUI builder (auto when TTY and no args).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print workflow summaries as JSON and exit.",
    )
    return parser.parse_args()


def _prompt(text: str) -> str:
    return input(text).strip()


def _prompt_default(label: str, default: str) -> str:
    suffix = f" [{default}]" if default else ""
    value = _prompt(f"{label}{suffix}: ")
    return value or default


def _prompt_yes_no(label: str, default: bool = False) -> bool:
    suffix = "Y/n" if default else "y/N"
    value = _prompt(f"{label} [{suffix}]: ").lower()
    if not value:
        return default
    return value in {"y", "yes"}


def _load_yaml(path: Path) -> Dict[str, Any]:
    try:
        import yaml  # type: ignore
    except Exception as exc:
        raise RuntimeError("PyYAML is required for workflow builder.") from exc
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return {}
    return payload


def _summarize_workflow(path: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    workflow_id = payload.get("id") or path.stem
    description = (payload.get("description") or "").strip()
    inputs = payload.get("inputs") or {}
    steps = payload.get("steps") or []
    capabilities = payload.get("capabilities_required") or []
    constraints = payload.get("constraints") or {}

    step_summaries: List[str] = []
    if isinstance(steps, list):
        for step in steps:
            if not isinstance(step, dict):
                continue
            step_id = step.get("id") or "step"
            action = step.get("action") or "action"
            step_summaries.append(f"{step_id}: {action}")

    return {
        "id": workflow_id,
        "path": str(path),
        "description": description,
        "inputs": inputs,
        "capabilities_required": capabilities,
        "constraints": constraints,
        "steps": step_summaries,
    }


def _resolve_paths(workflow_dir: str, workflow_paths: Optional[Sequence[str]]) -> List[Path]:
    if workflow_paths:
        paths = [Path(item).expanduser() for item in workflow_paths]
        missing = [str(path) for path in paths if not path.is_file()]
        if missing:
            raise FileNotFoundError("Workflow path(s) not found: " + ", ".join(missing))
        unique: List[Path] = []
        seen: set[str] = set()
        for path in paths:
            key = str(path.resolve())
            if key not in seen:
                seen.add(key)
                unique.append(path)
        return unique

    paths: List[Path] = []
    root = Path(workflow_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"Workflow directory not found: {root}")
    paths.extend(sorted(root.glob("*.yaml")))
    paths.extend(sorted(root.glob("*.yml")))
    return paths


def _collect_workflows(args: argparse.Namespace) -> List[Dict[str, Any]]:
    ids = set(args.workflow_id or [])
    summaries: List[Dict[str, Any]] = []
    for path in _resolve_paths(args.workflow_dir, args.workflow_path):
        payload = _load_yaml(path)
        if not payload:
            continue
        summary = _summarize_workflow(path, payload)
        if ids and summary["id"] not in ids:
            continue
        summaries.append(summary)
    return summaries


def _render_workflow_detail(item: Dict[str, Any]) -> str:
    lines = [f"Workflow: {item['id']}", f"- Path: {item['path']}"]
    if item.get("description"):
        lines.append(f"- Description: {item['description']}")
    if item.get("inputs"):
        lines.append("- Inputs:")
        for key, spec in item["inputs"].items():
            if isinstance(spec, dict):
                spec_desc = ", ".join(f"{k}={v}" for k, v in spec.items())
            else:
                spec_desc = str(spec)
            lines.append(f"  - {key}: {spec_desc}")
    if item.get("capabilities_required"):
        lines.append(f"- Capabilities: {', '.join(map(str, item['capabilities_required']))}")
    if item.get("constraints"):
        lines.append("- Constraints:")
        for key, value in item["constraints"].items():
            lines.append(f"  - {key}: {value}")
    if item.get("steps"):
        lines.append("- Steps:")
        for step in item["steps"]:
            lines.append(f"  - {step}")
    return "\n".join(lines)


def _select_workflows(summaries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not summaries:
        return []
    print("")
    print("Workflow presets:")
    for idx, item in enumerate(summaries, start=1):
        desc = f" - {item['description']}" if item.get("description") else ""
        print(f"{idx}) {item['id']}{desc}")
    while True:
        choice = _prompt("Select workflow (number, comma, 'all'): ").lower()
        if not choice:
            return []
        if choice == "all":
            return summaries
        indices = []
        for token in [item.strip() for item in choice.split(",") if item.strip()]:
            if not token.isdigit():
                continue
            indices.append(int(token))
        if not indices:
            print("Invalid selection.")
            continue
        selected = []
        for idx in indices:
            if 1 <= idx <= len(summaries):
                selected.append(summaries[idx - 1])
        if selected:
            return selected
        print("Invalid selection.")


def _run_validation(paths: List[str]) -> int:
    cmd = [sys.executable, "scripts/run_chappie.py", "--mode", "workflow", "--workflow-validate-only"]
    for path in paths:
        cmd.extend(["--workflow-path", path])
    return subprocess.call(cmd)


def _run_workflows(paths: List[str], output_root: Optional[str]) -> int:
    cmd = [sys.executable, "scripts/run_chappie.py", "--mode", "workflow"]
    for path in paths:
        cmd.extend(["--workflow-path", path])
    if output_root:
        cmd.extend(["--workflow-output-root", output_root])
    return subprocess.call(cmd)


def _should_use_tui(args: argparse.Namespace) -> bool:
    if args.tui:
        return True
    if not sys.stdin.isatty():
        return False
    if args.json:
        return False
    if args.execute or args.validate_only or args.workflow_path:
        return False
    return True


def _run_tui(args: argparse.Namespace) -> int:
    print("=" * 72)
    print("Chappie Workflow Builder (TUI)")
    print("=" * 72)

    workflow_dir = _prompt_default("Workflow dir", args.workflow_dir)
    args.workflow_dir = workflow_dir

    summaries = _collect_workflows(args)
    if not summaries:
        print("No workflows found.", file=sys.stderr)
        return 1

    selected = _select_workflows(summaries)
    if not selected:
        print("No workflows selected.")
        return 0

    print("")
    for item in selected:
        print(_render_workflow_detail(item))
        print("")

    paths = [item["path"] for item in selected]
    print("Auto-preflight: validating workflows...")
    validate_code = _run_validation(paths)
    if validate_code != 0:
        if not _prompt_yes_no("Validation failed. Continue anyway?", False):
            return validate_code

    output_root = args.workflow_output_root or _prompt_default("Output root (optional)", "")
    if output_root:
        args.workflow_output_root = output_root

    if _prompt_yes_no("Run selected workflows now?", False):
        return _run_workflows(paths, args.workflow_output_root)
    return 0


def main() -> int:
    args = parse_args()
    if _should_use_tui(args):
        try:
            return _run_tui(args)
        except EOFError:
            print("[WorkflowBuilder] Input closed; returning to Chappie.")
            return 0
        except KeyboardInterrupt:
            print("[WorkflowBuilder] Aborted; returning to Chappie.")
            return 0
        except (OSError, RuntimeError) as exc:
            print(f"[WorkflowBuilder] {exc}", file=sys.stderr)
            return 1

    try:
        summaries = _collect_workflows(args)
    except (OSError, RuntimeError) as exc:
        print(f"[WorkflowBuilder] {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(summaries, ensure_ascii=False, indent=2))
        return 0

    if not summaries:
        print("No workflows found.", file=sys.stderr)
        return 1

    if args.validate_only:
        paths = [item["path"] for item in summaries]
        return _run_validation(paths)

    if args.execute:
        paths = [item["path"] for item in summaries]
        return _run_workflows(paths, args.workflow_output_root)

    if sys.stdin.isatty():
        return _run_tui(args)
    print("No interactive input available. Use --execute or --validate-only.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
