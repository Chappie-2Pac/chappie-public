#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="List workflow definitions")
    parser.add_argument(
        "--workflow-dir",
        default="workflows/examples",
        help="Directory with workflow YAML files",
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
        "--json",
        action="store_true",
        help="Print JSON output",
    )
    return parser.parse_args()


def _load_yaml(path: Path) -> Dict[str, Any]:
    try:
        import yaml  # type: ignore
    except Exception as exc:
        raise RuntimeError("PyYAML is required for workflow registry.") from exc
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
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


def _resolve_paths(args: argparse.Namespace) -> List[Path]:
    paths: List[Path] = []
    if args.workflow_path:
        paths.extend([Path(item) for item in args.workflow_path])
    root = Path(args.workflow_dir)
    if root.exists():
        paths.extend(sorted(root.glob("*.yaml")))
        paths.extend(sorted(root.glob("*.yml")))
    return [path for path in paths if path.exists()]


def main() -> int:
    args = parse_args()
    ids = set(args.workflow_id or [])
    summaries: List[Dict[str, Any]] = []
    for path in _resolve_paths(args):
        payload = _load_yaml(path)
        if not payload:
            continue
        summary = _summarize_workflow(path, payload)
        if ids and summary["id"] not in ids:
            continue
        summaries.append(summary)

    if args.json:
        print(json.dumps(summaries, ensure_ascii=False, indent=2))
        return 0

    if not summaries:
        print("No workflows found.")
        return 0

    for item in summaries:
        print(f"Workflow: {item['id']}")
        print(f"- Path: {item['path']}")
        if item["description"]:
            print(f"- Description: {item['description']}")
        if item["inputs"]:
            print("- Inputs:")
            for key, spec in item["inputs"].items():
                if isinstance(spec, dict):
                    spec_desc = ", ".join(f"{k}={v}" for k, v in spec.items())
                else:
                    spec_desc = str(spec)
                print(f"  - {key}: {spec_desc}")
        if item["capabilities_required"]:
            print(f"- Capabilities: {', '.join(map(str, item['capabilities_required']))}")
        if item["constraints"]:
            print("- Constraints:")
            for key, value in item["constraints"].items():
                print(f"  - {key}: {value}")
        if item["steps"]:
            print("- Steps:")
            for step in item["steps"]:
                print(f"  - {step}")
        print("")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
