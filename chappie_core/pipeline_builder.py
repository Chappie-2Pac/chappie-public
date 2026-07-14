from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urlparse


MEDIA_AUDIO_EXT = {".mp3", ".wav", ".m4a", ".flac", ".ogg"}
MEDIA_VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov", ".avi"}
DOC_PDF_EXT = {".pdf"}
DOC_TEXT_EXT = {".txt", ".md", ".json", ".csv", ".tsv", ".html", ".htm"}

KEYWORDS = {
    "transcribe": {"transcribe", "stt", "speech", "audio", "video"},
    "ocr": {"ocr", "scan", "scanned", "scan pdf", "gescannt"},
    "pdf_images": {"diagram", "figure", "chart", "image", "bilder", "grafik"},
    "teach": {"teach", "teaching", "unit", "curriculum", "train", "fine-tune"},
    "quality": {"quality", "clean", "filter", "dedup", "kuratiert"},
    "evaluate": {"evaluate", "eval", "benchmark"},
    "search": {"search", "harvest", "internet", "web", "download", "torrent"},
    "download": {"download", "harvest", "torrent"},
    "full": {"full", "train", "teach", "curriculum"},
    "lite": {"lite", "quick", "fast", "minimal"},
}


@dataclass(frozen=True)
class PipelineTemplate:
    key: str
    title: str
    description: str
    default_request: str
    default_mode: Optional[str] = None
    default_search_terms: List[str] = field(default_factory=list)
    default_sources: List[str] = field(default_factory=list)
    feature_overrides: Dict[str, bool] = field(default_factory=dict)
    step_overrides: List[str] = field(default_factory=list)
    extra_args: List[str] = field(default_factory=list)


PIPELINE_TEMPLATES: List[PipelineTemplate] = [
    PipelineTemplate(
        key="pdf-diagrams",
        title="PDF diagrams -> images + OCR",
        description="Extract PDF images with OCR placeholders for diagram-heavy docs.",
        default_request="Extract PDF diagrams with OCR and image placeholders.",
        default_mode="lite",
        feature_overrides={"transcribe": True, "ocr_pdf": True, "pdf_images": True},
    ),
    PipelineTemplate(
        key="harvest-curate-teach",
        title="Harvest + Curate + Teach",
        description="Search, download, curate, and generate teaching units.",
        default_request="Harvest sources and teach an LLM on the topic.",
        default_mode="full",
        feature_overrides={
            "search": True,
            "download": True,
            "transcribe": True,
            "teach": True,
            "quality": True,
        },
    ),
    PipelineTemplate(
        key="mistral-copilot-training",
        title="Mistral copilot training prep",
        description="Prepare Chappie docs/courses for Mistral instruction tuning (stub train).",
        default_request="Prepare Chappie documentation for Mistral copilot training.",
        default_mode="full",
        default_sources=[
            "README.md",
            "BENUTZER_DOKUMENTATION.md",
            "ENTWICKLER_DOKUMENTATION.md",
            "CHAPPIE_LOGIC.md",
            "CHAPPIE_PROJEKT_DOKUMENTATION.md",
            "CHAPPIE_EXECUTION_CONTRACT.md",
            "CURATION_PLAYBOOK.md",
            "MISTRAL_COPILOT_DRAFT.md",
            "help",
            "kurs_chappie",
            "kurs_chappie_advanced",
            "kurs_chappie_complete",
            "kurs_chappie_projects",
        ],
        feature_overrides={
            "transcribe": True,
            "ocr_pdf": True,
            "teach": True,
            "quality": True,
            "evaluate": False,
        },
        extra_args=[
            "--pipeline-train-stub",
            "--pipeline-train-model-id",
            "mistral-copilot",
        ],
    ),
    PipelineTemplate(
        key="jetson-deploy-preflight",
        title="Jetson deploy preflight (lite)",
        description="Minimal scan+manifest to validate local pipeline wiring.",
        default_request="Jetson deploy preflight (local scan + manifest).",
        default_mode="lite",
        default_sources=["example_input"],
        feature_overrides={
            "search": False,
            "download": False,
            "transcribe": False,
            "ocr_pdf": False,
            "pdf_images": False,
            "teach": False,
            "quality": False,
            "evaluate": False,
        },
        step_overrides=["scan", "manifest"],
    ),
]


@dataclass
class PipelinePlan:
    name: str
    task: str
    mode: str
    args: List[str]
    features: Dict[str, bool]
    search_provider: str = "none"
    sources: List[str] = field(default_factory=list)
    search_terms: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def cli_command(self, python_executable: str = "python") -> str:
        return " ".join([python_executable, "scripts/run_chappie.py"] + self.args)


@dataclass
class PipelineProposal:
    request: str
    recommended: PipelinePlan
    alternatives: List[PipelinePlan] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    template: Optional[str] = None


class PipelineBuilder:
    def __init__(self, settings: Optional[Dict[str, Any]] = None) -> None:
        self.settings = settings or {}

    def build(
        self,
        request: str,
        *,
        sources: Optional[Sequence[str]] = None,
        search_terms: Optional[Sequence[str]] = None,
        mode_override: Optional[str] = None,
        template: Optional[str] = None,
    ) -> PipelineProposal:
        template_obj = self._resolve_template(template)
        sources_list = [str(item) for item in (sources or []) if str(item).strip()]
        terms_list = [str(item) for item in (search_terms or []) if str(item).strip()]
        normalized_request = (request or "").strip()
        if template_obj:
            if not normalized_request:
                normalized_request = template_obj.default_request
            if not sources_list and template_obj.default_sources:
                sources_list = list(template_obj.default_sources)
            if not terms_list and template_obj.default_search_terms:
                terms_list = list(template_obj.default_search_terms)
            if not mode_override and template_obj.default_mode:
                mode_override = template_obj.default_mode

        inferred = self._infer_features(normalized_request, sources_list, terms_list)
        mode = self._infer_mode(normalized_request, mode_override)
        task = self._infer_task(normalized_request)
        if template_obj and template_obj.feature_overrides:
            inferred.update(template_obj.feature_overrides)
        provider = self._infer_search_provider(inferred)

        if inferred["search"] and not terms_list:
            terms_list = self._derive_search_terms(normalized_request)
            if terms_list:
                inferred["derived_terms"] = True

        recommended = self._build_plan(
            name="recommended",
            task=task,
            mode=mode,
            features=inferred,
            sources=sources_list,
            search_terms=terms_list,
            provider=provider,
            step_overrides=template_obj.step_overrides if template_obj else None,
            extra_args=template_obj.extra_args if template_obj else None,
        )

        alternatives = []
        alt_mode = "full" if mode == "lite" else "lite"
        alternatives.append(
            self._build_plan(
                name=f"{alt_mode}_variant",
                task=task,
                mode=alt_mode,
                features=inferred,
                sources=sources_list,
                search_terms=terms_list,
                provider=provider,
                step_overrides=template_obj.step_overrides if template_obj else None,
                extra_args=template_obj.extra_args if template_obj else None,
            )
        )

        notes = []
        if inferred.get("derived_terms"):
            notes.append("Search terms derived from request.")
        if template and not template_obj:
            notes.append(f"Template not found: {template}")
        if template_obj:
            notes.append(f"Template applied: {template_obj.key}")
        if inferred["search"] and provider == "none":
            notes.append("Search provider not configured; update settings or pass explicit provider.")

        return PipelineProposal(
            request=normalized_request,
            recommended=recommended,
            alternatives=alternatives,
            notes=notes,
            template=template_obj.key if template_obj else None,
        )

    def _infer_task(self, request: str) -> str:
        if not request:
            return "custom"
        words = re.findall(r"[A-Za-z0-9]+", request)
        if not words:
            return "custom"
        return " ".join(words[:6])

    def _infer_mode(self, request: str, override: Optional[str]) -> str:
        if override in {"lite", "full"}:
            return override
        request_lower = request.lower()
        if self._contains_any(request_lower, KEYWORDS["full"]):
            return "full"
        if self._contains_any(request_lower, KEYWORDS["lite"]):
            return "lite"
        defaults = self.settings.get("pipeline_defaults", {})
        mode = str(defaults.get("mode", "lite") or "lite").lower()
        return "full" if mode == "full" else "lite"

    def list_templates(self) -> List[PipelineTemplate]:
        return list(PIPELINE_TEMPLATES)

    def _resolve_template(self, template: Optional[str]) -> Optional[PipelineTemplate]:
        if not template:
            return None
        token = self._normalize_template_key(template)
        for item in PIPELINE_TEMPLATES:
            if token == self._normalize_template_key(item.key):
                return item
        return None

    def _normalize_template_key(self, value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-")

    def _infer_features(
        self,
        request: str,
        sources: List[str],
        search_terms: List[str],
    ) -> Dict[str, bool]:
        request_lower = request.lower()
        source_kinds = self._summarize_sources(sources)
        transcribe = source_kinds["audio"] or source_kinds["video"]
        if self._contains_any(request_lower, KEYWORDS["transcribe"]):
            transcribe = True
        ocr_pdf = source_kinds["pdf"] and (
            self._contains_any(request_lower, KEYWORDS["ocr"])
            or self._contains_any(request_lower, KEYWORDS["pdf_images"])
        )
        pdf_images = source_kinds["pdf"] and self._contains_any(
            request_lower, KEYWORDS["pdf_images"]
        )
        if ocr_pdf or pdf_images:
            transcribe = True
        teach = self._contains_any(request_lower, KEYWORDS["teach"])
        quality = self._contains_any(request_lower, KEYWORDS["quality"])
        evaluate = self._contains_any(request_lower, KEYWORDS["evaluate"])
        search = self._contains_any(request_lower, KEYWORDS["search"]) or bool(search_terms)
        download = self._contains_any(request_lower, KEYWORDS["download"])

        return {
            "search": search,
            "download": download,
            "transcribe": transcribe,
            "ocr_pdf": ocr_pdf,
            "pdf_images": pdf_images,
            "teach": teach,
            "curriculum": teach,
            "quality": quality,
            "evaluate": evaluate,
        }

    def _infer_search_provider(self, features: Dict[str, bool]) -> str:
        if not features["search"]:
            return "none"
        provider = str(self.settings.get("search_provider", "none") or "none").lower()
        if provider in {
            "searxng",
            "qbittorrent",
            "duckduckgo",
            "openweb",
            "qbittorrent-cli",
            "qbittorrent_cli",
            "qb-cli",
            "qbt",
        }:
            if provider in {"qbittorrent_cli", "qb-cli", "qbt"}:
                return "qbittorrent-cli"
            return provider
        return "duckduckgo"

    def _summarize_sources(self, sources: List[str]) -> Dict[str, bool]:
        summary = {"pdf": False, "audio": False, "video": False, "text": False}
        for src in sources:
            ext = self._source_extension(src)
            if ext in DOC_PDF_EXT:
                summary["pdf"] = True
            if ext in MEDIA_AUDIO_EXT:
                summary["audio"] = True
            if ext in MEDIA_VIDEO_EXT:
                summary["video"] = True
            if ext in DOC_TEXT_EXT:
                summary["text"] = True
        return summary

    def _source_extension(self, source: str) -> str:
        raw = str(source or "").strip()
        if not raw:
            return ""
        parsed = urlparse(raw)
        path = parsed.path if parsed.scheme else raw
        return Path(path).suffix.lower()

    def _contains_any(self, text: str, tokens: set[str]) -> bool:
        return any(token in text for token in tokens)

    def _derive_search_terms(self, request: str) -> List[str]:
        words = re.findall(r"[A-Za-z0-9]+", request)
        if not words:
            return []
        return [" ".join(words[:6])]

    def _build_plan(
        self,
        *,
        name: str,
        task: str,
        mode: str,
        features: Dict[str, bool],
        sources: List[str],
        search_terms: List[str],
        provider: str,
        step_overrides: Optional[Sequence[str]] = None,
        extra_args: Optional[Sequence[str]] = None,
    ) -> PipelinePlan:
        args: List[str] = ["--mode", "llm-pipeline", "--no-run-settings"]
        reasons: List[str] = []
        warnings: List[str] = []

        if task:
            args.extend(["--pipeline-task", task])
        for src in sources:
            args.extend(["--pipeline-source", src])
        if step_overrides:
            steps = [step for step in step_overrides if str(step).strip()]
            for step in steps:
                args.extend(["--pipeline-step", str(step)])
            if steps:
                reasons.append(f"Template steps: {', '.join(steps)}.")

        if search_terms:
            for term in search_terms:
                args.extend(["--pipeline-search-term", term])

        if mode == "full":
            args.append("--pipeline-full")
        else:
            args.append("--pipeline-lite")

        args.append("--pipeline-auto-verify")

        if features["search"]:
            args.extend(["--pipeline-search-provider", provider])
            if provider == "searxng":
                searx_url = str(self.settings.get("searx_url") or "").strip()
                if searx_url:
                    args.extend(["--searx-url", searx_url])
                else:
                    warnings.append("Missing searx_url for SearxNG search.")
            if provider in {"duckduckgo", "openweb"}:
                reasons.append("Open web search via DuckDuckGo.")
            if provider == "qbittorrent":
                qb_url = str(self.settings.get("qb_url") or "").strip()
                qb_user = str(self.settings.get("qb_username") or "").strip()
                qb_pass = str(self.settings.get("qb_password") or "").strip()
                if qb_url:
                    args.extend(["--qb-url", qb_url])
                if qb_user:
                    args.extend(["--qb-username", qb_user])
                if qb_pass:
                    args.extend(["--qb-password", qb_pass])
                args.append("--pipeline-allow-torrents")
                if not (qb_url and qb_user and qb_pass):
                    warnings.append("qBittorrent credentials missing.")
            if provider == "qbittorrent-cli":
                qb_cli_command = str(self.settings.get("qb_cli_command") or "").strip()
                qb_cli_timeout = self.settings.get("qb_cli_timeout")
                if qb_cli_command:
                    args.extend(["--qb-cli-command", qb_cli_command])
                if isinstance(qb_cli_timeout, int):
                    args.extend(["--qb-cli-timeout", str(qb_cli_timeout)])
                args.append("--pipeline-allow-torrents")
                if not qb_cli_command:
                    warnings.append("qBittorrent CLI command missing.")
            reasons.append("Search enabled.")
        if features["download"]:
            args.append("--pipeline-download")
            args.append("--pipeline-download-search-results")
            reasons.append("Downloads enabled for search results.")
            defaults = self.settings.get("pipeline_defaults") or {}
            backend = str(defaults.get("download_backend", "auto") or "auto").strip().lower()
            if backend in {"auto", "aria2c", "transmission", "qbittorrent"}:
                args.extend(["--pipeline-download-backend", backend])
            wait_flag = defaults.get("download_wait")
            if wait_flag is False:
                args.append("--pipeline-download-no-wait")
            seed_flag = defaults.get("download_seed")
            if seed_flag:
                args.append("--pipeline-seed")
                ratio = defaults.get("download_seed_ratio")
                if isinstance(ratio, (int, float)):
                    args.extend(["--pipeline-seed-ratio", str(ratio)])
                minutes = defaults.get("download_seed_time_min")
                if isinstance(minutes, int):
                    args.extend(["--pipeline-seed-time-min", str(minutes)])
                upload = defaults.get("download_upload_kbps")
                if isinstance(upload, int):
                    args.extend(["--pipeline-upload-kbps", str(upload)])
            if backend == "transmission":
                host = str(defaults.get("transmission_host", "") or "").strip()
                if host:
                    args.extend(["--pipeline-transmission-host", host])
                port = defaults.get("transmission_port")
                if isinstance(port, int):
                    args.extend(["--pipeline-transmission-port", str(port)])
                user = str(defaults.get("transmission_user", "") or "").strip()
                if user:
                    args.extend(["--pipeline-transmission-user", user])
                password = str(defaults.get("transmission_pass", "") or "").strip()
                if password:
                    args.extend(["--pipeline-transmission-pass", password])

        if features["transcribe"]:
            args.append("--pipeline-transcribe")
            reasons.append("Transcribe enabled.")
        if features["ocr_pdf"]:
            args.append("--pipeline-transcribe-ocr-pdf")
            reasons.append("OCR enabled for PDFs.")
        if features["pdf_images"]:
            args.append("--pipeline-transcribe-pdf-images")
            reasons.append("PDF image extraction enabled.")
        if features["teach"]:
            args.append("--pipeline-teach-llm")
            args.append("--pipeline-curriculum")
            reasons.append("Teaching + curriculum enabled.")
        if features["quality"]:
            args.append("--pipeline-quality")
            reasons.append("Quality gate enabled.")
        if features["evaluate"]:
            args.append("--pipeline-evaluate")
            reasons.append("Evaluation enabled.")

        if extra_args:
            for arg in extra_args:
                token = str(arg).strip()
                if token:
                    args.append(token)

        if not sources and not features["search"]:
            warnings.append("No sources provided and search is disabled.")

        return PipelinePlan(
            name=name,
            task=task,
            mode=mode,
            args=args,
            features=dict(features),
            search_provider=provider,
            sources=list(sources),
            search_terms=list(search_terms),
            reasons=reasons,
            warnings=warnings,
        )
