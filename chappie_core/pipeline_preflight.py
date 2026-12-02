from __future__ import annotations

import importlib.util
import shutil
import subprocess
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse
from urllib.request import Request

from chappie_core.config_loader import load_config
from chappie_core.download_backends import available_backends
from chappie_core.pipeline_builder import PipelinePlan
from chappie_core.settings_store import get_pipeline_defaults, get_search_module
from chappie_core.network_policy import NetworkPolicy, load_network_policy, open_network_url
from chappie_core.tool_resolution import resolve_tool
from chappie_core.training_adapter import resolve_engine


@dataclass
class PreflightFinding:
    key: str
    status: str
    message: str
    hint: Optional[str] = None


@dataclass
class PreflightReport:
    findings: List[PreflightFinding] = field(default_factory=list)

    def add(self, status: str, key: str, message: str, hint: Optional[str] = None) -> None:
        self.findings.append(PreflightFinding(key=key, status=status, message=message, hint=hint))

    def has_errors(self) -> bool:
        return any(item.status == "error" for item in self.findings)

    def counts(self) -> Dict[str, int]:
        summary = {"ok": 0, "warn": 0, "error": 0}
        for item in self.findings:
            if item.status in summary:
                summary[item.status] += 1
        return summary


class PipelinePreflight:
    def __init__(
        self,
        settings: Optional[Dict[str, Any]] = None,
        *,
        tool_checker: Optional[Callable[[str], bool]] = None,
        module_checker: Optional[Callable[[str], bool]] = None,
        gpu_checker: Optional[Callable[[], bool]] = None,
        url_checker: Optional[Callable[[str], bool]] = None,
        network_policy: Optional[NetworkPolicy] = None,
    ) -> None:
        self.settings = settings or {}
        self._tool_checker = tool_checker or self._default_tool_checker
        self._module_checker = module_checker or self._default_module_checker
        self._gpu_checker = gpu_checker or self._default_gpu_checker
        self._url_checker = url_checker or self._default_url_checker
        self.network_policy = network_policy or load_network_policy(self.settings)

    def run(self, plan: PipelinePlan, *, allow_network: bool = False) -> PreflightReport:
        report = PreflightReport()
        defaults = get_pipeline_defaults(self.settings)

        if self._is_jetson_profile():
            reasons = self._jetson_gpu_reasons(plan, defaults)
            if reasons and not self._gpu_checker():
                report.add(
                    "error",
                    "gpu.jetson",
                    f"Jetson profile requires GPU for: {', '.join(reasons)}.",
                    "Ensure CUDA/Torch are available or run with --allow-cpu if needed.",
                )

        if plan.features.get("search"):
            self._check_search_provider(plan, report, allow_network=allow_network)

        if plan.features.get("download"):
            self._check_download_backend(defaults, report)

        if plan.features.get("transcribe"):
            self._check_transcribe(defaults, report)

        if plan.features.get("ocr_pdf"):
            self._check_ocr(defaults, report)

        if plan.features.get("pdf_images"):
            self._check_pdf_images(report)

        if plan.features.get("teach"):
            self._check_teach_llm(report)

        if self._should_check_training(plan):
            self._check_training(plan, report, defaults)

        return report

    def _should_check_training(self, plan: PipelinePlan) -> bool:
        args = list(plan.args or [])
        for flag in (
            "--pipeline-train-stub",
            "--pipeline-train-real",
            "--pipeline-train-engine",
            "--pipeline-train-script",
            "--pipeline-train-model-id",
            "--pipeline-train-allow-download",
            "--pipeline-train-dataset",
            "--pipeline-train-output-dir",
        ):
            if flag in args:
                return True
        return plan.mode == "full"

    @staticmethod
    def _has_flag(args: List[str], flag: str) -> bool:
        return flag in args

    @staticmethod
    def _arg_value(args: List[str], flag: str) -> Optional[str]:
        try:
            idx = args.index(flag)
        except ValueError:
            return None
        if idx + 1 >= len(args):
            return None
        value = args[idx + 1]
        return value if value and not value.startswith("--") else None

    def _resolve_training_engine(self, plan: PipelinePlan, defaults: Dict[str, Any]) -> str:
        args = list(plan.args or [])
        if self._has_flag(args, "--pipeline-train-stub"):
            return "stub"
        if self._has_flag(args, "--pipeline-train-real"):
            return "unsloth"
        value = self._arg_value(args, "--pipeline-train-engine")
        if value:
            return value
        if self._has_flag(args, "--pipeline-train-script"):
            return "script"
        if plan.mode == "lite":
            return "stub"
        if bool(defaults.get("train_stub", False)):
            return "stub"
        return str(defaults.get("train_engine", "auto") or "auto").strip().lower()

    def _check_training(
        self,
        plan: PipelinePlan,
        report: PreflightReport,
        defaults: Dict[str, Any],
    ) -> None:
        engine_name = self._resolve_training_engine(plan, defaults)
        args = list(plan.args or [])
        allow_download = self._has_flag(args, "--pipeline-train-allow-download")
        # The runtime applies the configured local model when the CLI does not
        # repeat it explicitly.  Preflight must resolve the same value or it
        # will reject a valid ``--pipeline-train-real`` invocation before the
        # runner gets a chance to use the local Qwen model.
        model_id = self._arg_value(args, "--pipeline-train-model-id")
        if not model_id:
            configured_model_id = defaults.get("train_model_id")
            if configured_model_id:
                model_id = str(configured_model_id).strip()

        if engine_name == "script":
            report.add("ok", "train.engine", "Training uses custom script.")
            return

        if engine_name == "stub":
            report.add(
                "warn",
                "train.stub",
                "Training is set to stub (no weights produced).",
                "Use --pipeline-train-real or --pipeline-train-engine unsloth/transformers.",
            )
            return

        engine = resolve_engine(engine_name)
        if not engine.available():
            report.add(
                "error",
                "train.engine_missing",
                f"Training engine '{engine.name}' script missing.",
                "Check scripts/ or set --pipeline-train-script.",
            )
            return

        required_modules: List[str] = []
        if engine.name == "unsloth":
            required_modules = ["unsloth", "datasets", "trl", "transformers", "torch"]
        elif engine.name == "transformers":
            required_modules = ["transformers", "datasets", "torch"]

        missing = [mod for mod in required_modules if not self._module_checker(mod)]
        if missing:
            report.add(
                "error",
                "train.deps",
                f"Training dependencies missing: {', '.join(missing)}",
                "Install the required packages in the active venv.",
            )

        if engine.name in {"unsloth", "transformers"}:
            if model_id:
                model_path = Path(model_id).expanduser()
                if not model_path.exists() and not allow_download:
                    report.add(
                        "error",
                        "train.model_source",
                        "Training model is not local and downloads are disabled.",
                        "Use a local model path or pass --pipeline-train-allow-download.",
                    )
            elif not allow_download:
                report.add(
                    "error",
                    "train.model_source",
                    "Training model not set; default would download from the internet.",
                    "Set --pipeline-train-model-id to a local path or allow downloads.",
                )

    def _jetson_gpu_reasons(self, plan: PipelinePlan, defaults: Dict[str, Any]) -> List[str]:
        reasons: List[str] = []
        if plan.features.get("transcribe") or plan.features.get("teach"):
            reasons.append("transcribe/teach")
        engine_name = self._resolve_training_engine(plan, defaults)
        if engine_name and engine_name != "stub":
            if engine_name == "script":
                reasons.append("train(script)")
            else:
                engine = resolve_engine(engine_name)
                if engine.requires_gpu:
                    reasons.append(f"train({engine.name})")
        return reasons

    def _is_jetson_profile(self) -> bool:
        profile = str(self.settings.get("profile") or "").strip().lower()
        return profile in {"jetson-orin-nano", "jetson", "orin", "orin-nano"}

    def _check_search_provider(
        self,
        plan: PipelinePlan,
        report: PreflightReport,
        *,
        allow_network: bool,
    ) -> None:
        provider = (plan.search_provider or "none").strip().lower()
        if provider == "none":
            report.add(
                "error",
                "search.provider",
                "Search provider not configured.",
                "Set search_provider to searxng, duckduckgo, qbittorrent, or qbittorrent-cli in settings.",
            )
            return
        module_config, module_enabled = get_search_module(self.settings, provider)
        if not module_enabled:
            report.add(
                "error",
                "search.module_disabled",
                f"Search module disabled: {provider}",
                "Enable it in settings search_modules.<provider>.enabled.",
            )
            return
        if provider in {"duckduckgo", "openweb"}:
            ddg_url = "https://duckduckgo.com/html/"
            safe_url, reason = self.network_policy.check_url(ddg_url, context="preflight_search")
            if not safe_url:
                report.add(
                    "error",
                    "search.openweb_policy",
                    f"DuckDuckGo blocked by network policy: {reason}",
                    "Update network_policy in settings if needed.",
                )
                return
            report.add("ok", "search.openweb", "Open web search via DuckDuckGo.")
            if allow_network and not self._url_checker(safe_url):
                report.add(
                    "warn",
                    "search.openweb_reach",
                    "DuckDuckGo not reachable.",
                    "Check network access.",
                )
            return
        if provider == "searxng":
            searx_url = str(
                module_config.get("url") or self.settings.get("searx_url") or ""
            ).strip()
            if not searx_url:
                report.add(
                    "error",
                    "search.searx_url",
                    "SearxNG URL missing.",
                    "Set searx_url in storage/settings.json.",
                )
                return
            safe_url, reason = self.network_policy.check_url(searx_url, context="preflight_search")
            if not safe_url:
                report.add(
                    "error",
                    "search.searx_policy",
                    f"SearxNG URL blocked by network policy: {reason}",
                    "Update network_policy or searx_url in settings.",
                )
                return
            report.add("ok", "search.searx_url", f"SearxNG URL set: {searx_url}")
            if allow_network and not self._url_checker(safe_url):
                report.add(
                    "warn",
                    "search.searx_reach",
                    "SearxNG not reachable.",
                    "Check network or update searx_url.",
                )
            return
        if provider == "qbittorrent":
            qb_url = str(module_config.get("url") or self.settings.get("qb_url") or "").strip()
            qb_user = str(
                module_config.get("username") or self.settings.get("qb_username") or ""
            ).strip()
            qb_pass = str(
                module_config.get("password") or self.settings.get("qb_password") or ""
            ).strip()
            if not (qb_url and qb_user and qb_pass):
                report.add(
                    "error",
                    "search.qbittorrent",
                    "qBittorrent credentials missing.",
                    "Set qb_url/qb_username/qb_password in settings.",
                )
                return
            safe_url, reason = self.network_policy.check_url(qb_url, context="preflight_search")
            if not safe_url:
                report.add(
                    "error",
                    "search.qbittorrent_policy",
                    f"qBittorrent URL blocked by network policy: {reason}",
                    "Update network_policy or qb_url in settings.",
                )
                return
            report.add("ok", "search.qbittorrent", f"qBittorrent configured: {qb_url}")
            if allow_network and not self._url_checker(safe_url):
                report.add(
                    "warn",
                    "search.qbittorrent_reach",
                    "qBittorrent not reachable.",
                    "Check network or update qb_url.",
                )
            return
        if provider == "qbittorrent-cli":
            qb_cli_command = str(
                module_config.get("command") or self.settings.get("qb_cli_command") or ""
            ).strip()
            if qb_cli_command:
                tokens = shlex.split(qb_cli_command)
                command = tokens[0] if tokens else ""
                if not command:
                    report.add(
                        "error",
                        "search.qbittorrent_cli",
                        "qBittorrent CLI command invalid.",
                        "Set qb_cli_command to a valid executable (e.g. qbt).",
                    )
                elif not self._tool_checker(command):
                    report.add(
                        "error",
                        "search.qbittorrent_cli",
                        f"qBittorrent CLI not found: {command}.",
                        "Install the CLI tool or update qb_cli_command.",
                    )
                else:
                    report.add(
                        "ok",
                        "search.qbittorrent_cli",
                        f"qBittorrent CLI ready: {command}.",
                    )
                return
            if self._tool_checker("qbt"):
                report.add("ok", "search.qbittorrent_cli", "qBittorrent CLI ready: qbt.")
            else:
                report.add(
                    "error",
                    "search.qbittorrent_cli",
                    "qBittorrent CLI not configured.",
                    "Set qb_cli_command or install qbt.",
                )

    def _check_download_backend(self, defaults: Dict[str, Any], report: PreflightReport) -> None:
        backend = str(defaults.get("download_backend", "auto") or "auto").strip().lower()
        availability = available_backends()
        if backend in {"aria2c", "transmission"}:
            if availability.get(backend, False):
                report.add("ok", "download.backend", f"Download backend: {backend}")
            else:
                report.add(
                    "warn",
                    "download.backend",
                    f"Download backend not available: {backend}",
                    "Install the backend or switch download_backend to auto.",
                )
            return
        if backend in {"auto", "none", ""}:
            if any(availability.values()):
                report.add("ok", "download.backend", "Download backend: auto (CLI available)")
            else:
                report.add(
                    "warn",
                    "download.backend",
                    "No CLI download backend detected.",
                    "Install aria2c/transmission or configure qBittorrent WebUI.",
                )

    def _check_transcribe(self, defaults: Dict[str, Any], report: PreflightReport) -> None:
        engine = str(defaults.get("transcribe_engine", "auto") or "auto").strip().lower()
        device = str(defaults.get("transcribe_device", "auto") or "auto").strip().lower()
        if device in {"auto", "cuda"} and not self._gpu_checker():
            report.add(
                "warn",
                "gpu.available",
                "GPU not detected for transcription.",
                "Use --allow-cpu or set transcribe_device=cpu if needed.",
            )
        if not self._tool_checker("ffmpeg"):
            report.add(
                "warn",
                "transcribe.ffmpeg",
                "ffmpeg not found; audio/video transcription may fail.",
                "Install ffmpeg for media conversion.",
            )
        available = {
            "faster-whisper": self._module_checker("faster_whisper"),
            "whisper": self._module_checker("whisper"),
            "vosk": self._module_checker("vosk"),
        }
        if engine == "auto":
            if any(available.values()):
                backends = [name for name, ok in available.items() if ok]
                report.add(
                    "ok",
                    "transcribe.backend",
                    f"Transcribe backends available: {', '.join(backends)}",
                )
            else:
                report.add(
                    "error",
                    "transcribe.backend",
                    "No transcription backend found.",
                    "Install faster-whisper, whisper, or vosk.",
                )
            return
        if engine in available and not available[engine]:
            report.add(
                "error",
                "transcribe.backend",
                f"Transcribe engine '{engine}' not installed.",
                f"Install the {engine} backend or switch to auto.",
            )
        else:
            report.add("ok", "transcribe.backend", f"Transcribe engine ready: {engine}")

    def _check_ocr(self, defaults: Dict[str, Any], report: PreflightReport) -> None:
        engine = str(defaults.get("transcribe_ocr_engine", "tesseract") or "tesseract").strip().lower()
        if engine == "easyocr":
            if not self._module_checker("easyocr"):
                report.add(
                    "error",
                    "ocr.pdf",
                    "easyocr not installed for OCR.",
                    "Install easyocr or switch to tesseract.",
                )
            if not self._tool_checker("pdftoppm"):
                report.add(
                    "error",
                    "ocr.pdftoppm",
                    "pdftoppm not found (required for easyocr OCR).",
                    "Install poppler-utils.",
                )
            return
        missing = []
        if not self._tool_checker("ocrmypdf"):
            missing.append("ocrmypdf")
        if not self._tool_checker("tesseract"):
            missing.append("tesseract")
        if missing:
            report.add(
                "error",
                "ocr.pdf",
                f"OCR dependencies missing: {', '.join(missing)}.",
                "Install ocrmypdf + tesseract.",
            )
        else:
            report.add("ok", "ocr.pdf", "OCR dependencies present (ocrmypdf + tesseract).")

    def _check_pdf_images(self, report: PreflightReport) -> None:
        if not self._tool_checker("pdfimages"):
            report.add(
                "error",
                "pdf.images",
                "pdfimages not found for PDF image extraction.",
                "Install poppler-utils.",
            )
        else:
            report.add("ok", "pdf.images", "PDF image extraction tool available (pdfimages).")

    def _check_teach_llm(self, report: PreflightReport) -> None:
        config = self._load_config()
        if config is None:
            report.add(
                "warn",
                "teach.config",
                "LLM config not found; cannot validate teaching backend.",
                "Run Chappie once to generate storage/config.json.",
            )
            return
        provider = (config.llm.provider or "none").strip().lower()
        if provider == "none":
            report.add(
                "error",
                "teach.provider",
                "LLM provider not configured for teaching.",
                "Set llm.provider in storage/config.json.",
            )
            return
        if provider == "transformers":
            if not self._module_checker("torch"):
                report.add(
                    "error",
                    "teach.deps",
                    "torch not installed for transformers teaching.",
                    "Install a CUDA-enabled torch build.",
                )
            if not self._module_checker("transformers"):
                report.add(
                    "error",
                    "teach.deps",
                    "transformers not installed for teaching.",
                    "Install transformers.",
                )
            device = (config.llm.device or "auto").strip().lower()
            if device in {"auto", "cuda"} and not self._gpu_checker():
                report.add(
                    "warn",
                    "teach.gpu",
                    "GPU not detected for transformers teaching.",
                    "Use --allow-cpu or adjust llm.device if needed.",
                )
            return
        if provider == "llama_cpp":
            binary = (config.llm.llama_cpp_binary or "llama-cli").strip()
            if not self._tool_checker(binary):
                report.add(
                    "error",
                    "teach.llama_cpp",
                    f"llama.cpp binary not found: {binary}.",
                    "Install llama.cpp or update llm.llama_cpp_binary.",
                )
            else:
                report.add("ok", "teach.llama_cpp", f"llama.cpp binary found: {binary}.")

    def _load_config(self):
        config_path = Path("storage") / "config.json"
        if not config_path.exists():
            return None
        try:
            return load_config(str(config_path))
        except Exception:
            return None

    def _default_tool_checker(self, tool: str) -> bool:
        return resolve_tool(tool) is not None

    def _default_module_checker(self, module: str) -> bool:
        return importlib.util.find_spec(module) is not None

    def _default_gpu_checker(self) -> bool:
        try:
            import torch

            if torch.cuda.is_available():
                return True
        except Exception:
            pass
        if shutil.which("nvidia-smi"):
            try:
                result = subprocess.run(
                    ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                    check=False,
                    capture_output=True,
                    text=True,
                )
            except Exception:
                return False
            return bool((result.stdout or "").strip())
        return False

    def _default_url_checker(self, url: str) -> bool:
        try:
            parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"}:
                return False
            req = Request(url, method="GET")
            with open_network_url(req, timeout=3) as resp:
                return 200 <= getattr(resp, "status", 200) < 500
        except Exception:
            return False
