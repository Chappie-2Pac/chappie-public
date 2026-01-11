from __future__ import annotations

import argparse
import json
import sys
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Sequence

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
        "--tui",
        action="store_true",
        help="Interactive TUI pipeline builder (auto when TTY and no args).",
    )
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


def _ask_list(label: str, *, defaults: Optional[Sequence[str]] = None) -> List[str]:
    items = [str(item) for item in (defaults or []) if str(item).strip()]
    while True:
        value = _prompt(f"{label} (enter to stop, 'clear' to reset): ")
        if not value:
            break
        if value.lower() == "clear":
            items = []
            continue
        items.append(value)
    return items


def _select_template(builder: PipelineBuilder) -> Optional[str]:
    templates = builder.list_templates()
    if not templates:
        return None
    print("")
    print("Pipeline presets:")
    print("0) No preset")
    for idx, item in enumerate(templates, start=1):
        print(f"{idx}) {item.key}: {item.title}")
        if item.description:
            print(f"   {item.description}")
    while True:
        choice = _prompt("Select preset: ")
        if not choice:
            return None
        if choice == "0":
            return None
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(templates):
                return templates[idx - 1].key
        print("Invalid preset selection.")


def _choose_mode(default_mode: str) -> str:
    options = [("auto", "Auto"), ("lite", "Lite"), ("full", "Full")]
    print("")
    print("Pipeline mode:")
    for idx, (value, label) in enumerate(options, start=1):
        marker = "*" if value == default_mode else " "
        print(f"{idx}) [{marker}] {label}")
    while True:
        choice = _prompt("Select mode (enter to keep default): ")
        if not choice:
            return default_mode
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(options):
                return options[idx - 1][0]
        print("Invalid mode selection.")


def _toggle_features(features: Dict[str, bool]) -> Dict[str, bool]:
    order = [
        ("search", "Search"),
        ("download", "Download"),
        ("transcribe", "Transcribe"),
        ("ocr_pdf", "OCR PDFs"),
        ("pdf_images", "PDF Images"),
        ("teach", "Teach"),
        ("quality", "Quality"),
        ("evaluate", "Evaluate"),
    ]
    while True:
        print("")
        print("Features (toggle by number, enter to continue):")
        for idx, (key, label) in enumerate(order, start=1):
            status = "on" if features.get(key) else "off"
            print(f"{idx}) {label}: {status}")
        raw = _prompt("Toggle: ")
        if not raw:
            break
        for token in [item.strip() for item in raw.split(",") if item.strip()]:
            if not token.isdigit():
                continue
            idx = int(token)
            if 1 <= idx <= len(order):
                key = order[idx - 1][0]
                features[key] = not features.get(key, False)
    return features


def _normalize_features(features: Dict[str, bool]) -> Dict[str, bool]:
    if features.get("ocr_pdf") or features.get("pdf_images"):
        features["transcribe"] = True
    if features.get("teach"):
        features["curriculum"] = True
    return features


def _select_search_provider(default: str) -> str:
    providers = [
        "searxng",
        "duckduckgo",
        "openweb",
        "qbittorrent",
        "qbittorrent-cli",
        "none",
    ]
    print("")
    print("Search provider:")
    for idx, value in enumerate(providers, start=1):
        marker = "*" if value == default else " "
        print(f"{idx}) [{marker}] {value}")
    while True:
        choice = _prompt("Select provider (enter to keep default): ")
        if not choice:
            return default
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(providers):
                return providers[idx - 1]
        print("Invalid provider selection.")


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


def _should_use_tui(args: argparse.Namespace) -> bool:
    if args.tui:
        return True
    if not sys.stdin.isatty():
        return False
    if args.list_templates or args.json:
        return False
    if args.request or args.source or args.search_term or args.template:
        return False
    return True


def _run_tui(builder: PipelineBuilder, args: argparse.Namespace, settings: dict) -> int:
    print("=" * 72)
    print("Chappie Pipeline Builder (TUI)")
    print("=" * 72)

    template_key = _select_template(builder)
    template_obj = builder._resolve_template(template_key) if template_key else None

    default_request = template_obj.default_request if template_obj else ""
    request = _prompt_default("Request/Goal", default_request)

    default_sources = template_obj.default_sources if template_obj else []
    sources = _ask_list("Source path", defaults=default_sources)

    default_terms = template_obj.default_search_terms if template_obj else []
    search_terms = _ask_list("Search term", defaults=default_terms)

    default_mode = "auto" if args.mode == "auto" else args.mode
    if template_obj and template_obj.default_mode:
        default_mode = template_obj.default_mode
    mode_override = _choose_mode(default_mode)
    mode_override = None if mode_override == "auto" else mode_override

    proposal = builder.build(
        request=request,
        sources=sources,
        search_terms=search_terms,
        mode_override=mode_override,
        template=template_key,
    )
    features = dict(proposal.recommended.features)
    features = _toggle_features(features)
    features = _normalize_features(features)

    provider = builder._infer_search_provider(features)
    if features.get("search"):
        provider = _select_search_provider(provider)
        if provider == "none":
            features["search"] = False

    plan = builder._build_plan(
        name="recommended",
        task=proposal.recommended.task,
        mode=proposal.recommended.mode,
        features=features,
        sources=proposal.recommended.sources,
        search_terms=proposal.recommended.search_terms,
        provider=provider,
        step_overrides=template_obj.step_overrides if template_obj else None,
        extra_args=template_obj.extra_args if template_obj else None,
    )

    if features.get("download") and not features.get("search"):
        plan.warnings.append("Download enabled without search; ensure URL sources are provided.")

    print("")
    print(_render_plan(plan))
    if proposal.notes:
        print("Notes:")
        for note in proposal.notes:
            print(f"- {note}")

    resume_entry = get_resume_entry()
    resume_payload = _resume_payload(resume_entry)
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

    preflight_report = None
    allow_network = False
    if not args.skip_preflight:
        if features.get("search"):
            allow_network = _prompt_yes_no("Allow network reachability checks?", False)
        preflight = PipelinePreflight(settings=settings)
        preflight_report = preflight.run(plan, allow_network=allow_network)
        print("")
        print(_render_preflight(preflight_report))

    if resume_payload and resume_payload.get("pending") and args.resume_if_pending:
        cmd = [sys.executable, "scripts/run_chappie_continue.py"]
        return subprocess.call(cmd)

    if resume_payload and resume_payload.get("pending"):
        if _prompt_yes_no("Resume pending run before starting a new pipeline?", False):
            cmd = [sys.executable, "scripts/run_chappie_continue.py"]
            return subprocess.call(cmd)

    if preflight_report and preflight_report.has_errors():
        if not _prompt_yes_no("Preflight errors found. Continue anyway?", False):
            return 1

    should_execute = args.execute or _prompt_yes_no("Run recommended plan now?", False)
    if not should_execute:
        return 0

    cmd = [sys.executable, "scripts/run_chappie.py"] + plan.args
    return subprocess.call(cmd)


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

    if _should_use_tui(args):
        return _run_tui(builder, args, settings)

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
