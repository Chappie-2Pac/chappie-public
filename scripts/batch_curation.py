#!/usr/bin/env python3
"""
Batch-curate a source directory into inbox batches and run the pipeline per batch.

Default behavior:
- Move files from the source into timestamped inbox batches (200 files per batch)
- Supports multiple --source entries (default: ~/Downloads)
- Include documents + PDFs + audio + video
- Run transcription (audio/video + PDF OCR), quality/eval, teaching units,
  teaching-quality filtering, and curriculum ordering
- Auto-install missing dependencies only when --auto-install is set
- Delete transcribed media/PDFs after the run
- Skip files already staged in existing inbox manifests
 - Use GPU for transcription and EasyOCR for PDFs when available
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.log_router import LogRouter
from chappie_core.settings_store import load_settings

DEFAULT_SOURCE = Path.home() / "Downloads"

DEFAULT_ALLOW = [
    "*.pdf",
    "*.md",
    "*.txt",
    "*.rst",
    "*.docx",
    "*.pptx",
    "*.html",
    "*.htm",
    "*.json",
    "*.csv",
    "*.tsv",
    "*.mp4",
    "*.mkv",
    "*.webm",
    "*.mov",
    "*.avi",
    "*.m4v",
    "*.mp3",
    "*.wav",
    "*.m4a",
    "*.flac",
]

DEFAULT_DENY = [
    "*_tmp*",
    "*.log",
    "*__pycache__*",
    "*custom-llm-lab*",
]


def _normalize_append_option(argv: Sequence[str], option: str) -> List[str]:
    normalized: List[str] = []
    i = 0
    option_eq = f"{option}="
    while i < len(argv):
        token = argv[i]
        if token == option and i + 1 < len(argv):
            value = argv[i + 1]
            normalized.append(f"{option_eq}{value}")
            i += 2
            continue
        normalized.append(token)
        i += 1
    return normalized


def _validate_train_model_id(model_id: Optional[str]) -> None:
    if not model_id:
        return
    candidate = Path(model_id).expanduser()
    prefixes = ("/", "./", "../", "storage/", "models/")
    if candidate.exists():
        return
    if any(model_id.startswith(prefix) for prefix in prefixes):
        raise SystemExit(
            f"Training model id points to {candidate}. File not found; "
            "provide an existing model path or use a Hugging Face id."
        )


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    normalized_argv = list(argv or sys.argv)
    normalized_argv = _normalize_append_option(normalized_argv, "--train-arg")
    parser = argparse.ArgumentParser(description="Batch-curate downloads and run pipeline")
    parser.add_argument(
        "--source",
        action="append",
        help="Source file or directory (repeatable, default: ~/Downloads)",
    )
    parser.add_argument(
        "--config",
        help="Chappie config file to pass to the pipeline",
    )
    parser.add_argument(
        "--inbox-root",
        default=str(Path("storage") / "inbox" / "downloads"),
        help="Inbox root for batches (default: storage/inbox/downloads)",
    )
    parser.add_argument(
        "--mode",
        choices=["copy", "move", "symlink"],
        default="move",
        help="How to stage files (default: move)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=200,
        help="Files per batch (default: 200)",
    )
    parser.add_argument(
        "--max-batches",
        type=int,
        default=0,
        help="Stop after this many batches (0 = no limit)",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        help="Stop staging a batch after this many bytes",
    )
    parser.add_argument(
        "--allow",
        action="append",
        help="Allowlist pattern (repeatable). Overrides default allowlist.",
    )
    parser.add_argument(
        "--deny",
        action="append",
        help="Denylist pattern (repeatable).",
    )
    parser.add_argument(
        "--allow-file",
        help="Path to allowlist patterns file",
    )
    parser.add_argument(
        "--deny-file",
        help="Path to denylist patterns file",
    )
    skip_group = parser.add_mutually_exclusive_group()
    skip_group.add_argument(
        "--skip-processed",
        dest="skip_processed",
        action="store_true",
        help="Skip files already staged in existing inbox manifests (default: enabled)",
    )
    skip_group.add_argument(
        "--no-skip-processed",
        dest="skip_processed",
        action="store_false",
        help="Allow re-staging files that were already processed",
    )
    parser.set_defaults(skip_processed=True)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be staged (no move/copy, no pipeline run)",
    )
    parser.add_argument(
        "--auto-install",
        dest="auto_install",
        action="store_true",
        default=False,
        help="Auto-install missing dependencies (default: disabled)",
    )
    parser.add_argument(
        "--no-auto-install",
        dest="auto_install",
        action="store_false",
        help="Disable auto-install and fail on missing dependencies (default)",
    )
    parser.add_argument(
        "--no-pipeline",
        action="store_true",
        help="Do not run the pipeline after staging",
    )
    pipeline_mode = parser.add_mutually_exclusive_group()
    pipeline_mode.add_argument(
        "--pipeline-full",
        action="store_true",
        help="Run full pipeline (external curator steps)",
    )
    pipeline_mode.add_argument(
        "--pipeline-lite",
        action="store_true",
        help="Run lite pipeline (internal-only steps)",
    )
    parser.add_argument(
        "--purge-source",
        dest="purge_source",
        action="store_true",
        default=True,
        help="Delete remaining items in source directory after batches (default: enabled)",
    )
    parser.add_argument(
        "--keep-source",
        dest="purge_source",
        action="store_false",
        help="Keep remaining items in source directory",
    )
    parser.add_argument(
        "--pipeline-task",
        default="Downloads Batch",
        help="Task name for pipeline runs",
    )
    parser.add_argument(
        "--run-id-prefix",
        help="Prefix for pipeline run ids (default: timestamp)",
    )
    parser.add_argument(
        "--pipeline-resume",
        action="store_true",
        help="Resume pipeline runs when manifests exist (requires --run-id-prefix)",
    )
    parser.add_argument(
        "--pipeline-step",
        action="append",
        help="Run only specific pipeline steps (repeatable)",
    )
    parser.add_argument(
        "--pipeline-start-at",
        help="Start pipeline at a step name",
    )
    parser.add_argument(
        "--pipeline-stop-after",
        help="Stop pipeline after a step name",
    )
    parser.add_argument(
        "--transcribe-engine",
        default="faster-whisper",
        choices=["auto", "faster-whisper", "whisper", "vosk"],
        help="Transcription engine (default: faster-whisper)",
    )
    parser.add_argument(
        "--transcribe-device",
        default="cuda",
        choices=["auto", "cpu", "cuda"],
        help="Transcription device (default: cuda)",
    )
    parser.add_argument(
        "--allow-cpu",
        action="store_true",
        help="Allow CPU fallback for pipeline steps that require GPU (explicit opt-in).",
    )
    parser.add_argument(
        "--transcribe-model",
        default="small",
        help="Transcription model name (default: small)",
    )
    parser.add_argument(
        "--auto-language",
        action="store_true",
        help="Enable auto-language detection for transcription",
    )
    parser.add_argument(
        "--ocr-lang",
        default="deu+eng",
        help="OCR language for PDFs (default: deu+eng)",
    )
    parser.add_argument(
        "--ocr-engine",
        default="tesseract",
        choices=["tesseract", "easyocr"],
        help="OCR engine for PDFs (default: tesseract)",
    )
    parser.add_argument(
        "--ocr-tessdata-prefix",
        help="TESSDATA_PREFIX override for OCR (directory with traineddata files)",
    )
    parser.add_argument(
        "--skip-ocr",
        action="store_true",
        help="Disable OCR for PDFs (avoids ocrmypdf dependency)",
    )
    parser.add_argument(
        "--teach-llm",
        action="store_true",
        help="Refine teaching units with an LLM",
    )
    parser.add_argument(
        "--teach-llm-provider",
        choices=["llama_cpp", "transformers"],
        help="LLM provider for teaching refinement",
    )
    parser.add_argument(
        "--teach-llm-model-path",
        help="GGUF model path for llama.cpp",
    )
    parser.add_argument(
        "--teach-llm-model-id",
        help="Model id for transformers",
    )
    parser.add_argument(
        "--teach-llm-thinking-mode",
        choices=["fast", "adaptive", "deep"],
        default="fast",
        help="Thinking mode for teaching refinement",
    )
    parser.add_argument(
        "--teach-llm-languages",
        default="de,en",
        help="Comma-separated languages for teaching refinement",
    )
    parser.add_argument(
        "--teach-llm-max-tokens",
        type=int,
        help="Max new tokens for teaching refinement",
    )
    parser.add_argument(
        "--teach-llm-temperature",
        type=float,
        help="Temperature for teaching refinement",
    )
    parser.add_argument(
        "--teach-llm-quantization",
        choices=["none", "4bit", "8bit"],
        default="none",
        help="Quantization mode for teaching refinement (transformers only)",
    )
    parser.add_argument(
        "--teach-llm-max-gpu-memory",
        type=float,
        help="Max GPU memory in GB for teach-LLM (transformers device_map auto)",
    )
    parser.add_argument(
        "--teach-llm-boost-mode",
        choices=["off", "safe", "full", "auto"],
        default="auto",
        help="Boost mode for teach-LLM refinement prompts",
    )
    parser.add_argument(
        "--teach-llm-boost-use-llm",
        action="store_true",
        help="Use the LLM to plan + generate boosted instructions",
    )
    parser.add_argument(
        "--teach-llm-boost-language",
        help="Override boost language (de/en)",
    )
    parser.add_argument(
        "--use-rkc",
        dest="use_rkc",
        action="store_true",
        default=True,
        help="Enable RKC gating for teaching units (default: enabled)",
    )
    parser.add_argument(
        "--no-rkc",
        dest="use_rkc",
        action="store_false",
        help="Disable RKC gating for teaching units",
    )
    teach_quality_group = parser.add_mutually_exclusive_group()
    teach_quality_group.add_argument(
        "--teach-quality",
        dest="teach_quality",
        action="store_true",
        help="Enable teaching unit quality gate (default: enabled)",
    )
    teach_quality_group.add_argument(
        "--no-teach-quality",
        dest="teach_quality",
        action="store_false",
        help="Disable teaching unit quality gate",
    )
    curriculum_group = parser.add_mutually_exclusive_group()
    curriculum_group.add_argument(
        "--curriculum",
        dest="curriculum",
        action="store_true",
        help="Enable curriculum ordering for teaching units (default: enabled)",
    )
    curriculum_group.add_argument(
        "--no-curriculum",
        dest="curriculum",
        action="store_false",
        help="Disable curriculum ordering",
    )
    parser.set_defaults(teach_quality=True, curriculum=True)
    parser.add_argument(
        "--skip-transcribe",
        action="store_true",
        help="Skip audio/video transcription + PDF OCR",
    )
    parser.add_argument(
        "--skip-analysis",
        action="store_true",
        help="Skip quality/evaluation steps",
    )
    parser.add_argument(
        "--delete-staged",
        dest="delete_staged",
        action="store_true",
        default=True,
        help="Delete staged files after pipeline (default: enabled)",
    )
    parser.add_argument(
        "--keep-staged",
        dest="delete_staged",
        action="store_false",
        help="Keep staged files after pipeline",
    )
    parser.add_argument(
        "--delete-except",
        action="append",
        default=["custom-llm-lab"],
        help="Do not delete if source path contains this marker (repeatable)",
    )
    train_group = parser.add_mutually_exclusive_group()
    train_group.add_argument(
        "--train-stub",
        dest="train_real",
        action="store_false",
        help="Use stub training (default)",
    )
    train_group.add_argument(
        "--train-real",
        dest="train_real",
        action="store_true",
        help="Run training script with Unsloth",
    )
    parser.set_defaults(train_real=False)
    parser.add_argument(
        "--train-model-id",
        help="Model id to fine-tune (Unsloth)",
    )
    parser.add_argument(
        "--train-output-dir",
        help="Output directory for trained model",
    )
    parser.add_argument(
        "--train-script",
        help="Custom training script path",
    )
    parser.add_argument(
        "--train-arg",
        action="append",
        help="Extra training script arg (repeatable)",
    )
    parser.add_argument(
        "--train-allow-download",
        action="store_true",
        help="Allow training scripts to download models",
    )
    return parser.parse_args(normalized_argv[1:])

def _load_manifest_stats(inbox_dir: Path) -> Tuple[int, int]:
    manifest_path = inbox_dir / "inbox_manifest.json"
    if not manifest_path.exists():
        return 0, 0
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return 0, 0
    if isinstance(payload, list):
        total_bytes = 0
        for item in payload:
            try:
                total_bytes += int(item.get("size", 0))
            except Exception:
                continue
        return len(payload), total_bytes
    return 0, 0


def _load_manifest_sources(inbox_dir: Path) -> List[str]:
    manifest_path = inbox_dir / "inbox_manifest.json"
    if not manifest_path.exists():
        return []
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    sources = []
    for item in payload:
        if item.get("dry_run"):
            continue
        source = item.get("source")
        if source:
            sources.append(str(Path(source).resolve()))
    return sources


def _collect_processed_sources(inbox_root: Path) -> set[str]:
    processed = set()
    if not inbox_root.exists():
        return processed
    for manifest_path in inbox_root.rglob("inbox_manifest.json"):
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, list):
            continue
        for item in payload:
            if item.get("dry_run"):
                continue
            source = item.get("source")
            if source:
                processed.add(str(Path(source).resolve()))
    return processed


def _collect_symlink_sources(inbox_dir: Path) -> set[str]:
    sources: set[str] = set()
    for path in inbox_dir.rglob("*"):
        if path.is_dir() or not path.is_symlink():
            continue
        try:
            resolved = path.resolve(strict=False)
        except Exception:
            continue
        sources.add(str(resolved))
    return sources


def _load_staged_sources(inbox_dir: Path) -> List[str]:
    sources = _load_manifest_sources(inbox_dir)
    if sources:
        return sources
    return sorted(_collect_symlink_sources(inbox_dir))


def _load_skip_list(path: Path) -> set[str]:
    if not path.exists():
        return set()
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    return {line.strip() for line in lines if line.strip()}


def _write_skip_list(path: Path, sources: set[str]) -> None:
    if not sources:
        if path.exists():
            path.unlink(missing_ok=True)
        return
    path.write_text("\n".join(sorted(sources)) + "\n", encoding="utf-8")


def _append_skip_list(path: Path, sources: set[str]) -> None:
    if not sources:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for source in sorted(sources):
            handle.write(f"{source}\n")


def _count_jsonl(path: Path) -> int:
    if path.is_dir():
        total = 0
        for candidate in sorted(path.glob("*.jsonl")):
            total += _count_jsonl(candidate)
        return total
    count = 0
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.strip():
                count += 1
    return count


def _detect_package_manager() -> Optional[str]:
    if shutil.which("pacman"):
        return "pacman"
    if shutil.which("apt-get"):
        return "apt"
    if shutil.which("dnf"):
        return "dnf"
    if shutil.which("brew"):
        return "brew"
    return None


def _sudo_prefix() -> List[str]:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return []
    if shutil.which("sudo"):
        return ["sudo"]
    return []


def _install_system_packages(packages: Iterable[str], *, ignore_errors: bool = False) -> None:
    manager = _detect_package_manager()
    if not manager:
        raise RuntimeError("No supported package manager found (pacman/apt-get/dnf/brew).")

    pkgs = [pkg for pkg in packages if pkg]
    if not pkgs:
        return

    prefix = _sudo_prefix()
    if manager == "pacman":
        cmd = prefix + ["pacman", "-S", "--noconfirm", "--needed"] + pkgs
        _run_install(cmd, ignore_errors=ignore_errors)
        return
    if manager == "apt":
        _run_install(prefix + ["apt-get", "update"], ignore_errors=ignore_errors)
        _run_install(prefix + ["apt-get", "install", "-y"] + pkgs, ignore_errors=ignore_errors)
        return
    if manager == "dnf":
        cmd = prefix + ["dnf", "install", "-y"] + pkgs
        _run_install(cmd, ignore_errors=ignore_errors)
        return
    if manager == "brew":
        cmd = ["brew", "install"] + pkgs
        _run_install(cmd, ignore_errors=ignore_errors)
        return


def _run_install(cmd: List[str], *, ignore_errors: bool = False) -> None:
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as exc:
        if ignore_errors:
            print(f"[Deps] Install failed (ignored): {' '.join(cmd)}")
            return
        raise RuntimeError(f"Dependency install failed: {' '.join(cmd)}") from exc


def _pip_install(packages: Iterable[str]) -> None:
    pkgs = [pkg for pkg in packages if pkg]
    if not pkgs:
        return
    cmd = [sys.executable, "-m", "pip", "install"] + pkgs
    _run_install(cmd, ignore_errors=False)


def _ensure_python_package(module: str, package: str) -> bool:
    try:
        __import__(module)
        return True
    except Exception:
        _pip_install([package])
        try:
            __import__(module)
            return True
        except Exception:
            return False


def _ensure_dependencies(
    *,
    auto_install: bool,
    transcribe_engine: str,
    ocr_engine: str,
    enable_ocr: bool,
    enable_transcribe: bool,
    enable_training: bool,
    tessdata_prefix: Optional[str],
) -> None:
    if not enable_transcribe and not enable_ocr:
        enable_transcribe = False

    missing_bins = []
    use_easyocr = enable_ocr and ocr_engine == "easyocr"
    use_tesseract = enable_ocr and ocr_engine != "easyocr"
    if enable_transcribe and not shutil.which("ffmpeg"):
        missing_bins.append("ffmpeg")
    if use_tesseract and not shutil.which("ocrmypdf"):
        missing_bins.append("ocrmypdf")
    if use_tesseract and not shutil.which("tesseract"):
        missing_bins.append("tesseract")
    if use_easyocr and not shutil.which("pdftoppm"):
        missing_bins.append("poppler-utils")

    if missing_bins:
        if not auto_install:
            raise RuntimeError(f"Missing system dependencies: {', '.join(missing_bins)}")
        print(f"[Deps] Installing system packages: {', '.join(missing_bins)}")
        _install_system_packages(missing_bins)

    if use_tesseract:
        langs = ["eng", "deu"]
        if shutil.which("tesseract"):
            try:
                env = None
                if tessdata_prefix:
                    env = dict(os.environ)
                    env["TESSDATA_PREFIX"] = str(Path(tessdata_prefix).expanduser())
                output = subprocess.check_output(
                    ["tesseract", "--list-langs"],
                    text=True,
                    env=env,
                )
                installed_langs = {line.strip() for line in output.splitlines() if line.strip()}
                missing_langs = [lang for lang in langs if lang not in installed_langs]
            except Exception:
                missing_langs = []
        else:
            missing_langs = []
        if missing_langs and auto_install:
            manager = _detect_package_manager()
            if manager == "apt":
                pkgs = [f"tesseract-ocr-{lang}" for lang in missing_langs]
            elif manager == "pacman":
                pkgs = [f"tesseract-data-{lang}" for lang in missing_langs]
            else:
                pkgs = []
            if pkgs:
                print(f"[Deps] Installing OCR language packs: {', '.join(pkgs)}")
                _install_system_packages(pkgs, ignore_errors=True)

    if enable_transcribe:
        engine = transcribe_engine
        if engine == "auto":
            engine = "faster-whisper"

        if engine == "faster-whisper":
            if not _ensure_python_package("faster_whisper", "faster-whisper"):
                if transcribe_engine == "auto":
                    _ensure_python_package("whisper", "openai-whisper")
                else:
                    raise RuntimeError("Failed to install faster-whisper.")
        elif engine == "whisper":
            if not _ensure_python_package("whisper", "openai-whisper"):
                raise RuntimeError("Failed to install openai-whisper.")
        elif engine == "vosk":
            if not _ensure_python_package("vosk", "vosk"):
                raise RuntimeError("Failed to install vosk.")

    if not enable_training:
        return

    if not auto_install:
        missing = []
        for module in ("unsloth", "trl", "transformers", "datasets"):
            try:
                __import__(module)
            except Exception:
                missing.append(module)
        try:
            __import__("torch")
        except Exception:
            missing.append("torch")
        if missing:
            raise RuntimeError(
                "Missing training dependencies: "
                + ", ".join(sorted(set(missing)))
                + ". Install them before running --train-real."
            )
        return

    for module, package in (
        ("unsloth", "unsloth"),
        ("trl", "trl"),
        ("transformers", "transformers"),
        ("datasets", "datasets"),
        ("accelerate", "accelerate"),
        ("bitsandbytes", "bitsandbytes"),
        ("peft", "peft"),
    ):
        _ensure_python_package(module, package)
    try:
        __import__("torch")
    except Exception as exc:
        raise RuntimeError(
            "PyTorch is missing. Install a CUDA-enabled torch build for training."
        ) from exc


def _delete_staged_files(
    *,
    inbox_dir: Path,
    except_markers: List[str],
) -> Tuple[int, int]:
    manifest_path = inbox_dir / "inbox_manifest.json"
    deleted = 0
    deleted_bytes = 0
    markers = [marker.lower() for marker in except_markers if marker]

    entries = None
    if manifest_path.exists():
        try:
            entries = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            entries = None

    if isinstance(entries, list):
        for entry in entries:
            source = str(entry.get("source", "")).lower()
            if any(marker in source for marker in markers):
                continue
            dest_raw = entry.get("dest")
            if not dest_raw:
                continue
            dest = Path(dest_raw)
            try:
                resolved = dest.resolve()
                resolved.relative_to(inbox_dir.resolve())
            except Exception:
                continue
            if not resolved.exists():
                continue
            try:
                size = resolved.stat().st_size
            except Exception:
                size = 0
            try:
                resolved.unlink()
                deleted += 1
                deleted_bytes += size
            except Exception:
                continue
    else:
        for path in inbox_dir.rglob("*"):
            if path.is_dir():
                continue
            if any(marker in str(path).lower() for marker in markers):
                continue
            try:
                size = path.stat().st_size
            except Exception:
                size = 0
            try:
                path.unlink()
                deleted += 1
                deleted_bytes += size
            except Exception:
                continue

    if manifest_path.exists():
        try:
            manifest_path.unlink()
        except Exception:
            pass

    try:
        if not any(inbox_dir.iterdir()):
            inbox_dir.rmdir()
    except Exception:
        pass

    return deleted, deleted_bytes


def _purge_source_dir(source: Path, except_markers: List[str]) -> Tuple[int, int]:
    deleted = 0
    deleted_bytes = 0
    markers = [marker.lower() for marker in except_markers if marker]

    for entry in source.iterdir():
        entry_name = entry.name.lower()
        if any(marker in entry_name for marker in markers):
            continue
        try:
            if entry.is_dir() and not entry.is_symlink():
                size = 0
                for path in entry.rglob("*"):
                    if path.is_file():
                        try:
                            size += path.stat().st_size
                        except Exception:
                            continue
                shutil.rmtree(entry, ignore_errors=True)
                deleted += 1
                deleted_bytes += size
            else:
                try:
                    size = entry.stat().st_size
                except Exception:
                    size = 0
                entry.unlink(missing_ok=True)
                deleted += 1
                deleted_bytes += size
        except Exception:
            continue

    return deleted, deleted_bytes


def _run_curation(
    *,
    sources: List[Path],
    inbox_dir: Path,
    mode: str,
    batch_size: int,
    max_bytes: Optional[int],
    allow: List[str],
    deny: List[str],
    allow_file: Optional[str],
    deny_file: Optional[str],
    skip_list: Optional[Path],
    dry_run: bool,
) -> None:
    script = Path("scripts") / "curation_inbox.py"
    cmd = [
        sys.executable,
        str(script),
        "--inbox",
        str(inbox_dir),
        "--mode",
        mode,
        "--max-files",
        str(batch_size),
    ]
    for source in sources:
        cmd.extend(["--source", str(source)])
    if max_bytes:
        cmd.extend(["--max-bytes", str(max_bytes)])
    for pattern in allow:
        cmd.extend(["--allow", pattern])
    for pattern in deny:
        cmd.extend(["--deny", pattern])
    if allow_file:
        cmd.extend(["--allow-file", allow_file])
    if deny_file:
        cmd.extend(["--deny-file", deny_file])
    if skip_list:
        cmd.extend(["--skip-list", str(skip_list)])
    if dry_run:
        cmd.append("--dry-run")
    subprocess.run(cmd, check=True)


def _run_pipeline(
    *,
    inbox_dir: Path,
    run_id: str,
    task: str,
    config_path: Optional[str],
    pipeline_full: bool,
    pipeline_lite: bool,
    transcribe_engine: str,
    transcribe_model: str,
    transcribe_device: str,
    auto_language: bool,
    ocr_engine: str,
    ocr_lang: str,
    ocr_tessdata_prefix: Optional[str],
    skip_transcribe: bool,
    skip_ocr: bool,
    skip_analysis: bool,
    train_real: bool,
    teach_llm: bool,
    teach_llm_provider: Optional[str],
    teach_llm_model_path: Optional[str],
    teach_llm_model_id: Optional[str],
    teach_llm_thinking_mode: str,
    teach_llm_languages: str,
    teach_llm_max_tokens: Optional[int],
    teach_llm_temperature: Optional[float],
    teach_llm_quantization: str,
    teach_llm_max_gpu_memory: Optional[float],
    teach_llm_boost_mode: str,
    teach_llm_boost_use_llm: bool,
    teach_llm_boost_language: Optional[str],
    use_rkc: bool,
    teach_quality: bool,
    curriculum: bool,
    train_model_id: Optional[str],
    train_output_dir: Optional[str],
    train_script: Optional[str],
    train_args: Optional[List[str]],
    train_allow_download: bool,
    allow_cpu: bool,
    pipeline_resume: bool,
    pipeline_step: Optional[List[str]],
    pipeline_start_at: Optional[str],
    pipeline_stop_after: Optional[str],
) -> None:
    script = Path("scripts") / "run_chappie.py"
    cmd = [
        sys.executable,
        str(script),
        *(["--config", config_path] if config_path else []),
        "--mode",
        "llm-pipeline",
        "--no-run-settings",
        "--pipeline-task",
        task,
        "--pipeline-run-id",
        run_id,
        "--pipeline-inbox",
        str(inbox_dir),
        "--pipeline-inbox-only",
        "--pipeline-auto-verify",
    ]
    if pipeline_resume:
        cmd.append("--pipeline-resume")
    if pipeline_step:
        for step in pipeline_step:
            cmd.extend(["--pipeline-step", step])
    if pipeline_start_at:
        cmd.extend(["--pipeline-start-at", pipeline_start_at])
    if pipeline_stop_after:
        cmd.extend(["--pipeline-stop-after", pipeline_stop_after])
    if pipeline_full:
        cmd.append("--pipeline-full")
    elif pipeline_lite:
        cmd.append("--pipeline-lite")
    if allow_cpu:
        cmd.append("--allow-cpu")
    if not skip_transcribe:
        cmd.extend(
            [
                "--pipeline-transcribe",
                "--pipeline-transcribe-engine",
                transcribe_engine,
                "--pipeline-transcribe-model",
                transcribe_model,
                "--pipeline-transcribe-device",
                transcribe_device,
            ]
        )
        if not skip_ocr:
            cmd.extend(
                [
                    "--pipeline-transcribe-ocr-pdf",
                    "--pipeline-transcribe-ocr-engine",
                    ocr_engine,
                    "--pipeline-transcribe-ocr-lang",
                    ocr_lang,
                ]
            )
            if ocr_tessdata_prefix:
                cmd.extend(["--pipeline-transcribe-ocr-tessdata", ocr_tessdata_prefix])
        if auto_language:
            cmd.append("--pipeline-transcribe-auto-language")
    if not skip_analysis:
        cmd.extend(["--pipeline-quality", "--pipeline-evaluate"])
    if train_real:
        cmd.append("--pipeline-train-real")
    else:
        cmd.append("--pipeline-train-stub")
    if train_allow_download:
        cmd.append("--pipeline-train-allow-download")
    if teach_llm:
        cmd.append("--pipeline-teach-llm")
        cmd.extend(["--pipeline-teach-llm-thinking-mode", teach_llm_thinking_mode])
        cmd.extend(["--pipeline-teach-llm-languages", teach_llm_languages])
        if teach_llm_provider:
            cmd.extend(["--pipeline-teach-llm-provider", teach_llm_provider])
        if teach_llm_model_path:
            cmd.extend(["--pipeline-teach-llm-model-path", teach_llm_model_path])
        if teach_llm_model_id:
            cmd.extend(["--pipeline-teach-llm-model-id", teach_llm_model_id])
        if teach_llm_max_tokens is not None:
            cmd.extend(["--pipeline-teach-llm-max-tokens", str(teach_llm_max_tokens)])
        if teach_llm_temperature is not None:
            cmd.extend(["--pipeline-teach-llm-temperature", str(teach_llm_temperature)])
        if teach_llm_quantization:
            cmd.extend(["--pipeline-teach-llm-quantization", teach_llm_quantization])
        if teach_llm_max_gpu_memory is not None:
            cmd.extend(["--pipeline-teach-llm-max-gpu-memory", str(teach_llm_max_gpu_memory)])
        if teach_llm_boost_mode:
            cmd.extend(["--pipeline-teach-llm-boost-mode", teach_llm_boost_mode])
        if teach_llm_boost_use_llm:
            cmd.append("--pipeline-teach-llm-boost-use-llm")
        if teach_llm_boost_language:
            cmd.extend(["--pipeline-teach-llm-boost-language", teach_llm_boost_language])
    if teach_quality:
        cmd.append("--pipeline-teach-quality")
    else:
        cmd.append("--pipeline-no-teach-quality")
    if use_rkc:
        cmd.append("--pipeline-rkc")
    else:
        cmd.append("--pipeline-no-rkc")
    if curriculum:
        cmd.append("--pipeline-curriculum")
    else:
        cmd.append("--pipeline-no-curriculum")
    if train_model_id:
        # The stub trainer treats the value as metadata and does not load a
        # model.  Do not make an offline smoke/batch run depend on a local
        # weights directory that is only needed by real training.
        if train_real or train_script:
            _validate_train_model_id(train_model_id)
        cmd.extend(["--pipeline-train-model-id", train_model_id])
    if train_output_dir:
        cmd.extend(["--pipeline-train-output-dir", train_output_dir])
    if train_script:
        cmd.extend(["--pipeline-train-script", train_script])
    if train_args and (train_real or train_script):
        for arg in train_args:
            cmd.append(f"--pipeline-train-arg={arg}")
    subprocess.run(cmd, check=True)


def main() -> None:
    args = parse_args()
    sources = [Path(value).expanduser() for value in (args.source or [])]
    if not sources:
        sources = [DEFAULT_SOURCE]
    for source in sources:
        if not source.exists():
            raise SystemExit(f"Source not found: {source}")

    if args.pipeline_resume and not args.run_id_prefix:
        raise SystemExit("--pipeline-resume requires --run-id-prefix.")

    if args.auto_install:
        log_router = LogRouter.from_settings(load_settings())
        log_router.log_security(
            {
                "event": "deps_auto_install_enabled",
                "script": "batch_curation",
                "source": ",".join(str(src) for src in sources),
            }
        )

    inbox_root = Path(args.inbox_root).expanduser()
    inbox_root.mkdir(parents=True, exist_ok=True)

    allow = args.allow if args.allow else list(DEFAULT_ALLOW)
    deny = list(DEFAULT_DENY)
    if args.deny:
        deny.extend(args.deny)

    run_id = (args.run_id_prefix or "").strip()
    if not run_id:
        run_id = datetime.now(timezone.utc).replace(tzinfo=None).strftime("%Y%m%d_%H%M%S")
    batch_index = 1
    max_batches = args.max_batches if args.max_batches and args.max_batches > 0 else None
    total_files = 0
    total_bytes = 0
    total_transcribed = 0
    total_teaching_units = 0
    total_training_ready = 0
    total_deleted = 0
    total_deleted_bytes = 0
    purged_items = 0
    purged_bytes = 0

    if not args.no_pipeline and not args.dry_run:
        _ensure_dependencies(
            auto_install=args.auto_install,
            transcribe_engine=args.transcribe_engine,
            ocr_engine=args.ocr_engine,
            enable_ocr=(not args.skip_transcribe and not args.skip_ocr),
            enable_transcribe=not args.skip_transcribe,
            enable_training=args.train_real,
            tessdata_prefix=args.ocr_tessdata_prefix,
        )

    processed_sources = _collect_processed_sources(inbox_root) if args.skip_processed else set()
    skip_list_path = inbox_root / ".skip_sources.txt"

    while True:
        if max_batches and batch_index > max_batches:
            break

        inbox_dir = inbox_root / f"{run_id}_batch{batch_index:02d}"
        inbox_dir.mkdir(parents=True, exist_ok=True)

        print(f"[Batch] Staging batch {batch_index} -> {inbox_dir}")
        if args.skip_processed:
            _write_skip_list(skip_list_path, processed_sources)
        _run_curation(
            sources=sources,
            inbox_dir=inbox_dir,
            mode=args.mode,
            batch_size=args.batch_size,
            max_bytes=args.max_bytes,
            allow=allow,
            deny=deny,
            allow_file=args.allow_file,
            deny_file=args.deny_file,
            skip_list=skip_list_path if args.skip_processed else None,
            dry_run=args.dry_run,
        )

        staged, staged_bytes = _load_manifest_stats(inbox_dir)
        print(f"[Batch] Staged files: {staged} ({staged_bytes} bytes)")
        if staged == 0:
            break
        if args.skip_processed:
            processed_sources.update(_load_manifest_sources(inbox_dir))
        total_files += staged
        total_bytes += staged_bytes

        if args.dry_run:
            print("[Batch] Dry-run enabled. Stopping after first batch.")
            break

        if not args.no_pipeline:
            if args.transcribe_device == "cpu" and not args.allow_cpu:
                raise SystemExit("Transcribe device is cpu. Use --allow-cpu to continue.")
            pipeline_run_id = f"{run_id}_batch{batch_index:02d}"
            print("[Batch] Running pipeline...")
            _run_pipeline(
                inbox_dir=inbox_dir,
                run_id=pipeline_run_id,
                task=args.pipeline_task,
                config_path=args.config,
                pipeline_full=args.pipeline_full,
                pipeline_lite=args.pipeline_lite,
                transcribe_engine=args.transcribe_engine,
                transcribe_model=args.transcribe_model,
                transcribe_device=args.transcribe_device,
                auto_language=args.auto_language,
                ocr_engine=args.ocr_engine,
                ocr_lang=args.ocr_lang,
                ocr_tessdata_prefix=args.ocr_tessdata_prefix,
                skip_transcribe=args.skip_transcribe,
                skip_ocr=args.skip_ocr,
                skip_analysis=args.skip_analysis,
                train_real=args.train_real,
                teach_llm=args.teach_llm,
                teach_llm_provider=args.teach_llm_provider,
                teach_llm_model_path=args.teach_llm_model_path,
                teach_llm_model_id=args.teach_llm_model_id,
                teach_llm_thinking_mode=args.teach_llm_thinking_mode,
                teach_llm_languages=args.teach_llm_languages,
                teach_llm_max_tokens=args.teach_llm_max_tokens,
                teach_llm_temperature=args.teach_llm_temperature,
                teach_llm_quantization=args.teach_llm_quantization,
                teach_llm_max_gpu_memory=args.teach_llm_max_gpu_memory,
                teach_llm_boost_mode=args.teach_llm_boost_mode,
                teach_llm_boost_use_llm=args.teach_llm_boost_use_llm,
                teach_llm_boost_language=args.teach_llm_boost_language,
                use_rkc=args.use_rkc,
                teach_quality=args.teach_quality,
                curriculum=args.curriculum,
                train_model_id=args.train_model_id,
                train_output_dir=args.train_output_dir,
                train_script=args.train_script,
                train_args=args.train_arg,
                train_allow_download=args.train_allow_download,
                allow_cpu=args.allow_cpu,
                pipeline_resume=args.pipeline_resume,
                pipeline_step=args.pipeline_step,
                pipeline_start_at=args.pipeline_start_at,
                pipeline_stop_after=args.pipeline_stop_after,
            )

            workspace = Path("storage") / "pipelines" / pipeline_run_id
            print(f"[Batch] Pipeline workspace: {workspace}")
            transcribed_path = workspace / "transcribed_text.jsonl"
            transcribed_dir = workspace / "transcribed_text"
            if not transcribed_path.exists() and transcribed_dir.exists():
                transcribed_path = transcribed_dir
            teaching_units_path = workspace / "teaching_units.jsonl"
            training_ready_path = workspace / "training_ready_units.jsonl"
            if transcribed_path.exists():
                count = _count_jsonl(transcribed_path)
                total_transcribed += count
                print(f"[Batch] Transcriptions: {count}")
            if teaching_units_path.exists():
                count = _count_jsonl(teaching_units_path)
                total_teaching_units += count
                print(f"[Batch] Teaching units: {count}")
            if training_ready_path.exists():
                count = _count_jsonl(training_ready_path)
                total_training_ready += count
                print(f"[Batch] Training-ready units: {count}")

            if args.delete_staged:
                deleted, deleted_bytes = _delete_staged_files(
                    inbox_dir=inbox_dir,
                    except_markers=args.delete_except,
                )
                total_deleted += deleted
                total_deleted_bytes += deleted_bytes
                if deleted:
                    print(f"[Batch] Deleted staged files: {deleted} ({deleted_bytes} bytes)")

        batch_index += 1

    if args.purge_source and not args.dry_run:
        for source in sources:
            if not source.exists() or not source.is_dir():
                continue
            deleted_items, deleted_bytes = _purge_source_dir(
                source=source,
                except_markers=args.delete_except,
            )
            purged_items += deleted_items
            purged_bytes += deleted_bytes

    print("[Batch] Summary")
    print(f"[Batch] Total files staged: {total_files}")
    print(f"[Batch] Total bytes staged: {total_bytes}")
    if total_transcribed:
        print(f"[Batch] Total transcriptions: {total_transcribed}")
    if total_teaching_units:
        print(f"[Batch] Total teaching units: {total_teaching_units}")
    if total_training_ready:
        print(f"[Batch] Total training-ready units: {total_training_ready}")
    if total_deleted:
        print(f"[Batch] Total deleted files: {total_deleted} ({total_deleted_bytes} bytes)")
    if purged_items:
        print(f"[Batch] Purged source items: {purged_items} ({purged_bytes} bytes)")


if __name__ == "__main__":
    main()
