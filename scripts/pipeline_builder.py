from __future__ import annotations

import argparse
import json
import sys
import subprocess
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.pipeline_builder import PipelineBuilder
from chappie_core.pipeline_preflight import PipelinePreflight
from chappie_core.session_state import build_resume_command, get_resume_entry
from chappie_core.settings_store import SETTINGS_PATH, load_settings


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chappie Pipeline Builder")
    parser.add_argument("--request", help="Goal/request for the pipeline builder")
    parser.add_argument("--source", action="append", help="Local source path (repeatable)")
    parser.add_argument("--search-term", action="append", help="Search term (repeatable)")
    parser.add_argument("--template", help="Pipeline template key")
    parser.add_argument("--list-templates", action="store_true", help="List available templates")
    parser.add_argument(
        "--mode",
        choices=["auto", "lite", "full"],
        default="auto",
        help="Override pipeline mode",
    )
    parser.add_argument("--preflight", action="store_true", help="Run preflight checks")
    parser.add_argument(
        "--preflight-network",
        action="store_true",
        help="Allow preflight network reachability checks",
    )
    parser.add_argument("--skip-preflight", action="store_true", help="Skip preflight when executing")
    parser.add_argument(
        "--resume-if-pending",
        action="store_true",
        help="Resume a pending run before starting a new pipeline",
    )
    parser.add_argument("--execute", action="store_true", help="Run recommended plan")
    parser.add_argument("--yes", action="store_true", help="Skip confirmation prompts")
    parser.add_argument("--json", action="store_true", help="Print proposal as JSON")
    return parser.parse_args()


def _prompt(text: str) -> str:
    try:
        return input(text).strip()
    except EOFError:
        return ""


def _ask_sources() -> List[str]:
    sources: List[str] = []
    while True:
        value = _prompt("Source path (enter to stop): ")
        if not value:
            break
        sources.append(value)
    return sources


def _render_plan(plan) -> str:
    lines = []
    lines.append(f"Plan: {plan.name} | mode={plan.mode} | task={plan.task}")
    if plan.sources:
        lines.append(f"Sources: {', '.join(plan.sources)}")
    if plan.search_terms:
        lines.append(f"Search terms: {', '.join(plan.search_terms)}")
    lines.append("Command:")
    lines.append(plan.cli_command())
    if plan.reasons:
        lines.append("Reasons:")
        lines.extend([f"- {reason}" for reason in plan.reasons])
    if plan.warnings:
        lines.append("Warnings:")
        lines.extend([f"- {warn}" for warn in plan.warnings])
    return "\n".join(lines)


def _render_preflight(report) -> str:
    counts = report.counts()
    lines = [
        f"Preflight: ok={counts['ok']} warn={counts['warn']} error={counts['error']}",
    ]
    for item in report.findings:
        lines.append(f"- {item.status.upper()} {item.key}: {item.message}")
        if item.hint:
            lines.append(f"  hint: {item.hint}")
    return "\n".join(lines)


def _resume_payload(entry: Optional[dict]) -> Optional[dict]:
    if not entry:
        return None
    payload = {
        "pending": bool(entry.get("pending")),
        "status": entry.get("status"),
        "updated_at": entry.get("updated_at"),
        "command": build_resume_command(entry),
        "continue_command": "python scripts/run_chappie_continue.py",
    }
    return payload


def main() -> int:
    args = parse_args()
    settings = load_settings(SETTINGS_PATH)
    builder = PipelineBuilder(settings=settings)

    if args.list_templates:
        templates = builder.list_templates()
        if args.json:
            payload = [
                {
                    "key": item.key,
                    "title": item.title,
                    "description": item.description,
                }
                for item in templates
            ]
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print("Templates:")
            for item in templates:
                print(f"- {item.key}: {item.title} | {item.description}")
        return 0

    request = args.request or ""
    if not request and sys.stdin.isatty() and not args.template:
        request = _prompt("Request/Goal: ")

    sources = args.source or []
    if not sources and sys.stdin.isatty():
        sources = _ask_sources()

    search_terms = args.search_term or []

    mode_override = None if args.mode == "auto" else args.mode
    proposal = builder.build(
        request=request,
        sources=sources,
        search_terms=search_terms,
        mode_override=mode_override,
        template=args.template,
    )
    resume_entry = get_resume_entry()
    resume_payload = _resume_payload(resume_entry)

    run_preflight = args.preflight or (args.execute and not args.skip_preflight)
    preflight_report = None
    if run_preflight:
        preflight = PipelinePreflight(settings=settings)
        preflight_report = preflight.run(
            proposal.recommended,
            allow_network=args.preflight_network,
        )

    if args.json:
        payload = {
            "request": proposal.request,
            "recommended": proposal.recommended.__dict__,
            "alternatives": [plan.__dict__ for plan in proposal.alternatives],
            "notes": proposal.notes,
            "template": proposal.template,
            "resume": resume_payload,
        }
        if preflight_report:
            payload["preflight"] = [item.__dict__ for item in preflight_report.findings]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if proposal.template:
            print(f"Template: {proposal.template}")
        print(_render_plan(proposal.recommended))
        if proposal.alternatives:
            print("")
            print("Alternatives:")
            for plan in proposal.alternatives:
                print(_render_plan(plan))
                print("")
        if proposal.notes:
            print("Notes:")
            for note in proposal.notes:
                print(f"- {note}")
        if resume_payload:
            print("")
            print("Resume:")
            print(f"- pending: {resume_payload['pending']}")
            if resume_payload.get("status"):
                print(f"- status: {resume_payload['status']}")
            if resume_payload.get("updated_at"):
                print(f"- updated_at: {resume_payload['updated_at']}")
            if resume_payload.get("command"):
                print(f"- command: {resume_payload['command']}")
            print(f"- continue: {resume_payload['continue_command']}")
        if preflight_report:
            print("")
            print(_render_preflight(preflight_report))

    if not args.execute:
        if preflight_report and preflight_report.has_errors():
            return 1
        return 0

    if resume_payload and resume_payload.get("pending") and args.resume_if_pending:
        cmd = [sys.executable, "scripts/run_chappie_continue.py"]
        return subprocess.call(cmd)

    if resume_payload and resume_payload.get("pending") and sys.stdin.isatty() and not args.yes:
        confirm_resume = _prompt("Resume pending run before starting a new pipeline? [y/N]: ").lower()
        if confirm_resume in {"y", "yes"}:
            cmd = [sys.executable, "scripts/run_chappie_continue.py"]
            return subprocess.call(cmd)

    if preflight_report and preflight_report.has_errors():
        if args.yes:
            print("Preflight errors detected. Continuing because --yes was supplied.")
        elif sys.stdin.isatty():
            confirm = _prompt("Preflight errors found. Continue anyway? [y/N]: ").lower()
            if confirm not in {"y", "yes"}:
                return 1
        else:
            return 1

    if not args.yes and sys.stdin.isatty():
        confirm = _prompt("Run recommended plan now? [y/N]: ").lower()
        if confirm not in {"y", "yes"}:
            return 0

    cmd = [sys.executable, "scripts/run_chappie.py"] + proposal.recommended.args
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
