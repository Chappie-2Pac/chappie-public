#!/usr/bin/env python3
"""
Chappie Diagnostics & Health Check
"""

import importlib
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.core import ChappieCore
from chappie_core.config import ChappieConfig
from chappie_core.constraints import ConstraintKernel
from chappie_core.lifecycle import LifecycleManager
from chappie_core.system_probe import detect_gpu
from chappie_core.settings_store import SETTINGS_PATH, load_settings
from chappie_core.tool_resolution import resolve_tool
from chappie_core.tool_resolution import rust_engine_path


PACKAGE_CHECKS = [
    "pydantic",
    "yaml",
    "orjson",
    "transformers",
    "torch",
    "bitsandbytes",
    "huggingface_hub",
    "faster_whisper",
    "whisper",
    "vosk",
    "langdetect",
    "llama_cpp",
]

BINARY_CHECKS = [
    "ffmpeg",
    "tmux",
    "ocrmypdf",
    "tesseract",
    "cargo",
    "rustc",
    "llama-cli",
    "nvidia-smi",
]

PROVIDER_FILE = ROOT / "storage" / "config.llm.provider"
CONFIG_FILE = ROOT / "storage" / "config.json"


def _check_import(name: str) -> dict:
    try:
        module = importlib.import_module(name)
        version = getattr(module, "__version__", None)
        return {"ok": True, "version": version, "error": None}
    except Exception as exc:
        return {"ok": False, "version": None, "error": str(exc)}


def _check_binary(name: str) -> dict:
    path = resolve_tool(name)
    return {"ok": bool(path), "path": path}


def _resolve_llama_cli() -> str | None:
    """Resolve the executable actually used by the llama.cpp adapter."""

    for candidate in ("llama-cli", "main", "llama"):
        path = resolve_tool(candidate)
        if path:
            return path
    return None


def _list_tesseract_languages() -> list[str]:
    if not shutil.which("tesseract"):
        return []
    try:
        result = subprocess.run(
            ["tesseract", "--list-langs"],
            check=False,
            capture_output=True,
            text=True,
        )
    except Exception:
        return []
    lines = (result.stdout or "").splitlines()
    languages = []
    for line in lines:
        line = line.strip()
        if not line or line.lower().startswith("list of available languages"):
            continue
        languages.append(line)
    return languages


def _read_llm_provider() -> str | None:
    if PROVIDER_FILE.exists():
        value = PROVIDER_FILE.read_text(encoding="utf-8").strip().lower()
        return value or None
    if CONFIG_FILE.exists():
        try:
            payload = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            return None
        if isinstance(payload, dict):
            llm = payload.get("llm") or {}
            if isinstance(llm, dict):
                provider = llm.get("provider")
                if provider:
                    return str(provider).strip().lower()
    return None


def _read_default_ocr_lang() -> str:
    try:
        settings = load_settings(SETTINGS_PATH)
    except Exception:
        return ""
    defaults = settings.get("pipeline_defaults") or {}
    value = str(defaults.get("transcribe_ocr_lang") or "").strip()
    return value


def _split_langs(raw: str) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"[+,\\s]+", raw)
    return [part for part in (p.strip() for p in parts) if part]


def _missing_tesseract_langs(default_lang: str, available: list[str]) -> list[str]:
    if not default_lang or not available:
        return []
    wanted = [lang.lower() for lang in _split_langs(default_lang)]
    available_set = {lang.lower() for lang in available}
    return [lang for lang in wanted if lang not in available_set]


def _gpu_runtime_blocked(report: dict) -> bool:
    """Return whether the configured LLM provider requires unavailable CUDA."""

    gpu = report.get("gpu") or {}
    provider = str(gpu.get("provider_hint") or "transformers").strip().lower()
    return provider == "transformers" and not bool(gpu.get("cuda_available"))


def collect_diagnostics() -> dict:
    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "core": {},
        "packages": {},
        "binaries": {},
        "gpu": {},
        "tesseract_languages": [],
        "ocr_default_lang": "",
        "capabilities": {},
        "missing": [],
        "required_missing": [],
    }

    try:
        config = ChappieConfig()
        report["core"]["config_loaded"] = True
        constraints = ConstraintKernel()
        report["core"]["constraints_loaded"] = True
        lifecycle = LifecycleManager()
        report["core"]["lifecycle_ready"] = True
        core = ChappieCore(
            config=config,
            constraints=constraints,
            lifecycle=lifecycle,
        )
        report["core"]["core_initialized"] = True
        report["core"]["self_description"] = bool(core.self_description)
    except Exception as exc:
        report["core"]["error"] = str(exc)

    for name in PACKAGE_CHECKS:
        report["packages"][name] = _check_import(name)

    for name in BINARY_CHECKS:
        report["binaries"][name] = _check_binary(name)

    report["tesseract_languages"] = _list_tesseract_languages()
    report["ocr_default_lang"] = _read_default_ocr_lang()

    provider = _read_llm_provider()
    use_torch = provider in (None, "", "transformers")
    report["gpu"] = detect_gpu(use_torch=use_torch)
    report["gpu"]["provider_hint"] = provider

    packages = report["packages"]
    binaries = report["binaries"]
    has_transformers = packages.get("transformers", {}).get("ok") and packages.get("torch", {}).get("ok")
    has_bits = packages.get("bitsandbytes", {}).get("ok")
    llama_cli_path = _resolve_llama_cli()
    if llama_cli_path and not binaries.get("llama-cli", {}).get("ok"):
        # Keep the raw check visible, but record that an adapter-compatible
        # legacy binary (`main`/`llama`) was found.
        binaries["llama-cli"] = {
            "ok": True,
            "path": llama_cli_path,
            "resolved_alias": Path(llama_cli_path).name,
        }
    has_llama_cli = bool(llama_cli_path)
    has_llama_cpp = packages.get("llama_cpp", {}).get("ok")
    has_ffmpeg = binaries.get("ffmpeg", {}).get("ok")
    has_whisper = (
        packages.get("faster_whisper", {}).get("ok")
        or packages.get("whisper", {}).get("ok")
        or packages.get("vosk", {}).get("ok")
    )
    has_ocr = binaries.get("ocrmypdf", {}).get("ok") and binaries.get("tesseract", {}).get("ok")
    has_rust_toolchain = binaries.get("cargo", {}).get("ok") and binaries.get("rustc", {}).get("ok")
    rust_chunk = rust_engine_path(
        ROOT / "rust_tools" / "chappie_chunk_engine", "chappie_chunk_engine"
    )
    rust_dedup = rust_engine_path(
        ROOT / "rust_tools" / "chappie_dedup_engine", "chappie_dedup_engine"
    )
    rust_missing = [
        name
        for name, path in (
            ("rust_chunk_engine", rust_chunk),
            ("rust_dedup_engine", rust_dedup),
        )
        if not (path.is_file() and os.access(path, os.X_OK))
    ]

    report["capabilities"] = {
        "llm_transformers": bool(has_transformers),
        "llm_quant_4bit": bool(has_transformers and has_bits and report["gpu"].get("cuda_available")),
        # Chappie's supported adapter invokes a local llama.cpp executable;
        # merely importing the optional Python binding is not enough.
        "llm_llama_cpp": bool(has_llama_cli),
        "llm_llama_cpp_python_binding": bool(has_llama_cpp),
        "transcribe_audio": bool(has_ffmpeg and has_whisper),
        "ocr_pdf": bool(has_ocr),
        "rust_engines": bool(has_rust_toolchain and not rust_missing),
    }

    missing = []
    for name, info in packages.items():
        if not info.get("ok"):
            missing.append(name)
    for name, info in binaries.items():
        if not info.get("ok"):
            missing.append(name)
    missing.extend(rust_missing)
    report["missing"] = missing
    report["required_missing"] = [
        name for name in ("cargo", "rustc") if not binaries.get(name, {}).get("ok")
    ] + rust_missing
    return report


def render_diagnostics(report: dict) -> bool:
    print("== Chappie Diagnostics ==")
    core = report.get("core", {})
    if core.get("config_loaded"):
        print("OK Config loaded")
    if core.get("constraints_loaded"):
        print("OK Constraints loaded")
    if core.get("lifecycle_ready"):
        print("OK Lifecycle manager ready")
    if core.get("core_initialized"):
        print("OK Core initialized")
    if core.get("self_description"):
        print("OK Self description available")
    if core.get("error"):
        print("FAIL Core diagnostics")
        print(f"  Reason: {core.get('error')}")
        return False

    gpu = report.get("gpu", {})
    gpu_runtime_blocked = _gpu_runtime_blocked(report)
    if gpu.get("cuda_available"):
        name = gpu.get("device_name") or "GPU"
        memory = gpu.get("memory_gb")
        if memory:
            print(f"OK GPU available: {name} ({memory} GB)")
        else:
            print(f"OK GPU available: {name}")
    elif gpu.get("hardware_visible"):
        print("WARN GPU visible to nvidia-smi, but the selected CUDA runtime is unavailable.")
        if gpu.get("cuda_runtime_error"):
            print(f"  Reason: {gpu['cuda_runtime_error']}")
        print("  GPU-first paths remain blocked; no silent CPU fallback is assumed.")
    else:
        print("INFO GPU not detected (CUDA not available).")
    if gpu_runtime_blocked:
        print("WARN Configured transformers LLM requires a usable CUDA runtime.")

    missing = report.get("missing") or []
    if missing:
        print("WARN Missing optional dependencies:")
        for item in missing:
            print(f"- {item}")

    required_missing = report.get("required_missing") or []
    if required_missing:
        print("FAIL Required runtime components missing:")
        for item in required_missing:
            print(f"- {item}")

    langs = report.get("tesseract_languages") or []
    if langs:
        print("INFO Tesseract languages:", ", ".join(langs))
    default_lang = report.get("ocr_default_lang") or ""
    if default_lang:
        print(f"INFO OCR default lang: {default_lang}")
        missing = _missing_tesseract_langs(default_lang, langs)
        if missing:
            print("WARN OCR language data missing:", ", ".join(missing))

    if required_missing:
        return False
    if gpu_runtime_blocked:
        print("STATUS: DEGRADED")
        return False
    print("STATUS: HEALTHY")
    return True


def run_diagnostics() -> bool:
    report = collect_diagnostics()
    return render_diagnostics(report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Chappie health diagnostics")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the collected diagnostic report as JSON",
    )
    args = parser.parse_args(argv)
    report = collect_diagnostics()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        core_error = (report.get("core") or {}).get("error")
        required_missing = report.get("required_missing") or []
        return 0 if not (
            report.get("error")
            or core_error
            or required_missing
            or _gpu_runtime_blocked(report)
        ) else 1
    return 0 if render_diagnostics(report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
