#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.pipeline_builder import (
    DOC_PDF_EXT,
    DOC_TEXT_EXT,
    MEDIA_AUDIO_EXT,
    MEDIA_VIDEO_EXT,
    PipelineBuilder,
    PipelinePlan,
)
from chappie_core.pipeline_preflight import PipelinePreflight
from chappie_core.settings_store import SETTINGS_PATH, load_settings


class VerifierReport:
    def __init__(self) -> None:
        self.items: List[Dict[str, Any]] = []

    def add(self, module: str, status: str, message: str, hint: Optional[str] = None) -> None:
        payload = {"module": module, "status": status, "message": message}
        if hint:
            payload["hint"] = hint
        self.items.append(payload)

    def counts(self) -> Dict[str, int]:
        summary = {"ok": 0, "warn": 0, "error": 0}
        for item in self.items:
            status = item.get("status")
            if status in summary:
                summary[status] += 1
        return summary

    def has_errors(self) -> bool:
        return any(item.get("status") == "error" for item in self.items)

    def has_warnings(self) -> bool:
        return any(item.get("status") == "warn" for item in self.items)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Auto Pipebuilder Verifier")
    parser.add_argument("--request", help="Pipeline intent / goal")
    parser.add_argument("--source", action="append", help="Local source path (repeatable)")
    parser.add_argument("--search-term", action="append", help="Search term (repeatable)")
    parser.add_argument("--template", help="Pipeline template key")
    parser.add_argument("--mode", choices=["auto", "lite", "full"], default="auto")
    parser.add_argument("--plan-json", help="Path to pipeline_builder --json output")
    parser.add_argument("--preflight-network", action="store_true", help="Allow network reachability checks")
    parser.add_argument("--fail-on-warn", action="store_true", help="Exit non-zero on warnings")
    parser.add_argument("--json", action="store_true", help="Print JSON report")
    return parser.parse_args()


def _load_plan_from_json(path: Path) -> PipelinePlan:
    payload = json.loads(path.read_text(encoding="utf-8"))
    plan_data = payload.get("recommended") if isinstance(payload, dict) else None
    if not isinstance(plan_data, dict):
        raise ValueError("plan-json must include a recommended plan.")

    features = plan_data.get("features")
    if not isinstance(features, dict):
        features = {}
    return PipelinePlan(
        name=str(plan_data.get("name") or "recommended"),
        task=str(plan_data.get("task") or "custom"),
        mode=str(plan_data.get("mode") or "lite"),
        args=list(plan_data.get("args") or []),
        features=features,
        search_provider=str(plan_data.get("search_provider") or "none"),
        sources=list(plan_data.get("sources") or []),
        search_terms=list(plan_data.get("search_terms") or []),
        reasons=list(plan_data.get("reasons") or []),
        warnings=list(plan_data.get("warnings") or []),
    )


def _summarize_sources(sources: List[str]) -> Dict[str, bool]:
    summary = {"pdf": False, "audio": False, "video": False, "text": False}
    for src in sources:
        ext = _source_extension(src)
        if ext in DOC_PDF_EXT:
            summary["pdf"] = True
        if ext in MEDIA_AUDIO_EXT:
            summary["audio"] = True
        if ext in MEDIA_VIDEO_EXT:
            summary["video"] = True
        if ext in DOC_TEXT_EXT:
            summary["text"] = True
    return summary


def _source_extension(source: str) -> str:
    raw = str(source or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    path = parsed.path if parsed.scheme else raw
    return Path(path).suffix.lower()


def _verify_sources(plan: PipelinePlan, report: VerifierReport) -> None:
    if not plan.sources:
        report.add(
            "sources",
            "warn",
            "No sources configured.",
            "Add --source or enable search.",
        )
        return
    missing: List[str] = []
    for src in plan.sources:
        parsed = urlparse(src)
        if parsed.scheme and parsed.scheme not in {"file"}:
            continue
        path = Path(parsed.path if parsed.scheme else src).expanduser()
        if not path.exists():
            missing.append(str(path))
    if missing:
        report.add(
            "sources",
            "warn",
            f"Missing source paths: {', '.join(missing)}",
            "Verify paths or adjust --source.",
        )
    else:
        report.add("sources", "ok", "All source paths exist.")


def _verify_pipeline_logic(plan: PipelinePlan, report: VerifierReport) -> None:
    features = plan.features
    sources = _summarize_sources(plan.sources)
    if features.get("download") and not features.get("search"):
        report.add(
            "download",
            "warn",
            "Download enabled without search results.",
            "Enable search or disable download.",
        )
    if features.get("transcribe") and not any(sources.values()) and not features.get("search"):
        report.add(
            "transcribe",
            "warn",
            "Transcription enabled but no audio/video/pdf/text sources detected.",
            "Add sources or disable transcribe.",
        )
    if features.get("ocr_pdf") and not sources["pdf"] and not features.get("search"):
        report.add(
            "ocr",
            "warn",
            "OCR for PDF enabled but no PDF sources detected.",
            "Add PDF sources or disable OCR.",
        )
    if features.get("pdf_images") and not sources["pdf"] and not features.get("search"):
        report.add(
            "pdf_images",
            "warn",
            "PDF image extraction enabled but no PDF sources detected.",
            "Add PDF sources or disable pdf_images.",
        )
    report.add("pipeline", "ok", "Pipeline flags validated.")


def _merge_preflight(report: VerifierReport, preflight_report) -> None:
    for finding in preflight_report.findings:
        module = str(finding.key or "preflight").split(".", 1)[0]
        report.add(module, finding.status, finding.message, finding.hint)


def main() -> int:
    args = parse_args()
    settings = load_settings(SETTINGS_PATH)
    builder = PipelineBuilder(settings=settings)

    if args.plan_json:
        plan = _load_plan_from_json(Path(args.plan_json))
    else:
        request = args.request or ""
        sources = args.source or []
        search_terms = args.search_term or []
        mode_override = None if args.mode == "auto" else args.mode
        proposal = builder.build(
            request=request,
            sources=sources,
            search_terms=search_terms,
            mode_override=mode_override,
            template=args.template,
        )
        plan = proposal.recommended

    report = VerifierReport()
    _verify_sources(plan, report)
    _verify_pipeline_logic(plan, report)

    preflight = PipelinePreflight(settings=settings)
    preflight_report = preflight.run(plan, allow_network=args.preflight_network)
    _merge_preflight(report, preflight_report)

    if args.json:
        payload = {
            "plan": plan.__dict__,
            "checks": report.items,
            "summary": report.counts(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        counts = report.counts()
        print("Auto Pipebuilder Verifier")
        print(f"Plan: {plan.mode} | task={plan.task}")
        print(f"Summary: ok={counts['ok']} warn={counts['warn']} error={counts['error']}")
        for item in report.items:
            status = item.get("status", "").upper()
            module = item.get("module", "check")
            message = item.get("message", "")
            print(f"- {status} {module}: {message}")
            hint = item.get("hint")
            if hint:
                print(f"  hint: {hint}")

    if report.has_errors():
        return 1
    if report.has_warnings() and args.fail_on_warn:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
