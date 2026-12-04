#!/usr/bin/env python3
"""
Transcribe audio/video files, OCR PDFs, and extract text/HTML into JSONL.
"""

from __future__ import annotations

import argparse
import ctypes
import difflib
import inspect
import fnmatch
import hashlib
import html as html_lib
import json
import os
import re
import shutil
import site
import subprocess
import sys
import tempfile
import wave
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.transcribe_utils import looks_like_garbage_transcript


AUDIO_EXT = {
    ".mp3",
    ".wav",
    ".flac",
    ".m4a",
    ".ogg",
    ".aac",
    ".opus",
    ".wma",
}

VIDEO_EXT = {
    ".mp4",
    ".mkv",
    ".avi",
    ".mov",
    ".wmv",
    ".flv",
    ".webm",
    ".m4v",
}

PDF_EXT = {".pdf"}
HTML_EXT = {".html", ".htm"}
TEXT_EXT = {
    ".txt",
    ".md",
    ".rst",
    ".csv",
    ".tsv",
    ".json",
    ".yaml",
    ".yml",
    ".log",
}

SUBTITLE_EXT = {".srt", ".vtt"}
SUBTITLE_SUFFIXES = (
    "_en",
    ".en",
    "-en",
    "_de",
    ".de",
    "-de",
    "_eng",
    ".eng",
    "_deu",
    ".deu",
)

TEXT_TYPE_OVERRIDES = {
    ".md": "markdown",
    ".rst": "rst",
    ".csv": "csv",
    ".tsv": "tsv",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".log": "log",
}


def _ensure_cuda_libs() -> None:
    if os.environ.get("CHAPPIE_SKIP_CUDA_LIBS") == "1":
        return
    candidates = []
    for base in site.getsitepackages() + [site.getusersitepackages()]:
        if not base:
            continue
        root = Path(base)
        for sub in (
            "nvidia/cudnn/lib",
            "nvidia/cublas/lib",
            "nvidia/cusolver/lib",
            "nvidia/cusparse/lib",
            "nvidia/cufft/lib",
            "nvidia/cuda_runtime/lib",
        ):
            path = root / sub
            if path.exists():
                candidates.append(str(path))
    if not candidates:
        return
    existing = os.environ.get("LD_LIBRARY_PATH", "")
    parts = [p for p in existing.split(":") if p]
    updated = False
    for path in candidates:
        if path not in parts:
            parts.insert(0, path)
            updated = True
    if updated:
        os.environ["LD_LIBRARY_PATH"] = ":".join(parts)
    for path in candidates:
        lib_root = Path(path)
        for candidate in lib_root.glob("libcudnn*.so.9"):
            try:
                ctypes.CDLL(str(candidate))
            except OSError:
                continue


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Transcribe media to JSONL")
    parser.add_argument(
        "--input",
        default="train_candidates.jsonl",
        help="Input JSONL with paths",
    )
    parser.add_argument(
        "--output",
        default="transcribed_text.jsonl",
        help="Output JSONL for transcriptions",
    )
    parser.add_argument(
        "--output-mode",
        choices=["single", "per-file"],
        default="single",
        help="Output mode: single JSONL or per-file JSONL",
    )
    parser.add_argument(
        "--output-dir",
        help="Directory for per-file output (default: <output>/transcribed_text)",
    )
    parser.add_argument(
        "--engine",
        choices=["auto", "faster-whisper", "whisper", "vosk"],
        default="auto",
        help="Transcription engine",
    )
    parser.add_argument(
        "--model",
        default="small",
        help="Transcription model name",
    )
    parser.add_argument(
        "--language",
        default=None,
        help="Language hint (e.g. en, de)",
    )
    parser.add_argument(
        "--auto-language",
        action="store_true",
        help="Auto-detect language and route models when possible",
    )
    parser.add_argument(
        "--language-map",
        help=(
            "JSON mapping or JSON file path for language routing "
            "(e.g. '{\"de\":{\"engine\":\"vosk\",\"model\":\"/path\"}}')."
        ),
    )
    parser.add_argument(
        "--language-detect-model",
        default="tiny",
        help="Model name for language detection (faster-whisper/whisper)",
    )
    parser.add_argument(
        "--language-detect-seconds",
        type=int,
        default=30,
        help="Seconds to sample for language detection (0 = full file)",
    )
    parser.add_argument(
        "--device",
        default="auto",
        help="Device hint (auto, cpu, cuda)",
    )
    parser.add_argument(
        "--faster-whisper-batch-size",
        type=int,
        default=0,
        help="faster-whisper batch size (0 = default)",
    )
    parser.add_argument(
        "--faster-whisper-beam-size",
        type=int,
        default=0,
        help="faster-whisper beam size (0 = default)",
    )
    parser.add_argument(
        "--faster-whisper-compute-type",
        default="",
        help="faster-whisper compute type (e.g. float16, int8_float16)",
    )
    parser.add_argument(
        "--faster-whisper-cpu-threads",
        type=int,
        default=0,
        help="faster-whisper CPU threads (0 = default)",
    )
    parser.add_argument(
        "--faster-whisper-vad-filter",
        action="store_true",
        help="Enable VAD filtering for faster-whisper",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=200_000,
        help="Max characters per output entry",
    )
    parser.add_argument(
        "--ocr-pdf",
        action="store_true",
        help="Enable OCR for PDFs using ocrmypdf",
    )
    parser.add_argument(
        "--ocr-engine",
        choices=["tesseract", "easyocr"],
        default="tesseract",
        help="OCR engine for PDFs (default: tesseract)",
    )
    parser.add_argument(
        "--ocr-policy",
        choices=["off", "fallback", "heuristic", "force"],
        default="heuristic",
        help="OCR policy (off, fallback, heuristic, force).",
    )
    parser.add_argument(
        "--ocr-lang",
        default="eng",
        help="OCR language for PDFs",
    )
    parser.add_argument(
        "--ocr-tessdata-prefix",
        help="Override TESSDATA_PREFIX for OCR (tesseract language data path)",
    )
    parser.add_argument(
        "--pdf-images",
        action="store_true",
        help="Extract PDF images and insert placeholders into text output",
    )
    parser.add_argument(
        "--pdf-images-dir",
        help="Directory for extracted PDF images (default: <output>/pdf_images)",
    )
    parser.add_argument(
        "--prefer-subtitles",
        action="store_true",
        help="Prefer matching .srt/.vtt subtitles over ASR for media files (legacy).",
    )
    parser.add_argument(
        "--subtitle-policy",
        choices=["off", "prefer", "require"],
        default="off",
        help="Subtitle policy (off, prefer, require).",
    )
    parser.add_argument(
        "--subtitle-quality-check",
        action="store_true",
        help="Enable subtitle quality checks before accepting subtitles.",
    )
    parser.add_argument(
        "--subtitle-min-chars",
        type=int,
        default=200,
        help="Minimum subtitle characters to accept as transcript.",
    )
    parser.add_argument(
        "--subtitle-min-words",
        type=int,
        default=0,
        help="Minimum subtitle words to accept (0 = disabled).",
    )
    parser.add_argument(
        "--subtitle-min-alnum-ratio",
        type=float,
        default=0.0,
        help="Minimum subtitle alnum ratio (0 = disabled).",
    )
    parser.add_argument(
        "--subtitle-max-repeat-line-ratio",
        type=float,
        default=0.0,
        help="Maximum ratio of repeated subtitle lines (0 = disabled).",
    )
    parser.add_argument(
        "--subtitle-audit",
        action="store_true",
        help="Run ASR alongside subtitles and record audit metrics.",
    )
    parser.add_argument(
        "--subtitle-audit-threshold",
        type=float,
        default=0.85,
        help="Similarity threshold to flag subtitle audit mismatches.",
    )
    parser.add_argument(
        "--subtitle-audit-output",
        help="Override subtitle audit JSONL output path.",
    )
    parser.add_argument(
        "--subtitle-audit-fallback",
        action="store_true",
        help="Fallback to ASR when subtitle audit mismatch is flagged.",
    )
    parser.add_argument(
        "--subtitle-missing-path",
        help="Path for JSONL listing media without usable subtitles.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip files already present in output",
    )
    parser.add_argument(
        "--denylist-path",
        help="Path to denylist (skip matches and append invalid media paths)",
    )
    return parser.parse_args()


def _normalize_language(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    return value.strip().lower().split("-")[0].split("_")[0]


def _load_denylist(path: Optional[Path]) -> Tuple[List[str], set[str]]:
    if not path or not path.exists():
        return [], set()
    patterns: List[str] = []
    seen: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        patterns.append(entry)
        seen.add(entry)
    return patterns, seen


def _matches_denylist(path: Path, name: str, patterns: List[str]) -> bool:
    path_str = str(path)
    lower_path = path_str.lower()
    lower_name = name.lower()
    for pattern in patterns:
        if not pattern:
            continue
        if pattern == path_str or pattern == name:
            return True
        lower_pattern = pattern.lower()
        if fnmatch.fnmatch(path_str, pattern) or fnmatch.fnmatch(name, pattern):
            return True
        if fnmatch.fnmatch(lower_path, lower_pattern) or fnmatch.fnmatch(lower_name, lower_pattern):
            return True
    return False


def _append_denylist(
    path: Path,
    denylist_path: Path,
    patterns: List[str],
    seen: set[str],
    reason: str,
) -> bool:
    entry = str(path)
    if entry in seen:
        return False
    if _matches_denylist(path, path.name, patterns):
        return False
    denylist_path.parent.mkdir(parents=True, exist_ok=True)
    with denylist_path.open("a", encoding="utf-8") as handle:
        handle.write(entry + "\n")
    seen.add(entry)
    patterns.append(entry)
    print(f"[Transcribe] Added to denylist: {path} ({reason})", file=sys.stderr)
    return True


def _load_language_map(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {}
    path = Path(raw)
    payload = raw
    if path.exists():
        payload = path.read_text(encoding="utf-8")
    try:
        data = json.loads(payload)
    except Exception as exc:
        raise ValueError("language-map must be valid JSON or a JSON file path.") from exc
    if not isinstance(data, dict):
        raise ValueError("language-map must be a JSON object.")
    return {str(k).lower(): v for k, v in data.items()}


def _resolve_route_entry(
    entry: Any,
    *,
    default_engine: str,
    default_model: str,
) -> Dict[str, Optional[str]]:
    if entry is None:
        return {"engine": default_engine, "model": default_model, "language": None}
    if isinstance(entry, str):
        engine = default_engine
        if engine == "auto" and Path(entry).exists():
            engine = "vosk"
        elif engine == "auto":
            engine = "faster-whisper"
        return {"engine": engine, "model": entry, "language": None}
    if isinstance(entry, dict):
        engine = entry.get("engine") or default_engine
        model = entry.get("model") or default_model
        language = entry.get("language")
        return {"engine": engine, "model": model, "language": language}
    return {"engine": default_engine, "model": default_model, "language": None}


class LanguageRouter:
    def __init__(self, mapping: Dict[str, Any], *, default_engine: str, default_model: str) -> None:
        self.mapping = {str(k).lower(): v for k, v in mapping.items()}
        self.default_engine = default_engine
        self.default_model = default_model

    def resolve(self, language: Optional[str]) -> Dict[str, Optional[str]]:
        key = _normalize_language(language)
        entry = None
        if key:
            entry = self.mapping.get(key)
        if entry is None:
            entry = self.mapping.get("default")
        return _resolve_route_entry(
            entry, default_engine=self.default_engine, default_model=self.default_model
        )


class LanguageDetector:
    def __init__(self, *, model_name: str, device: str, sample_seconds: int) -> None:
        self.model_name = model_name
        self.device = device
        self.sample_seconds = sample_seconds
        self._backend: Optional[str] = None
        self._model = None

    def detect(self, source_path: Path) -> Optional[str]:
        backend = self._ensure_backend()
        if backend is None:
            return None

        sample_path = None
        try:
            if self.sample_seconds != 0:
                sample_path = extract_audio(source_path, duration=self.sample_seconds)
            else:
                sample_path = extract_audio(source_path, duration=None)
            if backend == "faster-whisper":
                segments, info = self._model.transcribe(
                    str(sample_path),
                    language=None,
                    beam_size=1,
                    best_of=1,
                    temperature=0,
                )
                _ = list(segments)
                return _normalize_language(getattr(info, "language", None))
            if backend == "whisper":
                result = self._model.transcribe(str(sample_path), language=None)
                return _normalize_language(result.get("language"))
        except Exception:
            return None
        finally:
            if sample_path and sample_path.exists():
                sample_path.unlink(missing_ok=True)
        return None

    def _ensure_backend(self) -> Optional[str]:
        if self._backend:
            return self._backend
        if self.device in {"cuda", "auto"}:
            _ensure_cuda_libs()
        try:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(self.model_name, device=self.device)
            self._backend = "faster-whisper"
            return self._backend
        except Exception:
            pass
        try:
            import whisper

            self._model = whisper.load_model(self.model_name)
            self._backend = "whisper"
            return self._backend
        except Exception:
            self._backend = None
            return None


def _detect_language_from_text(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    sample = text.strip()
    if len(sample) < 20:
        return None
    try:
        from langdetect import detect  # type: ignore
    except Exception:
        return None


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        text = data.strip()
        if text:
            self._parts.append(text)

    def get_text(self) -> str:
        return "\n".join(self._parts).strip()


def read_text_file(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except Exception:
        return None


def extract_html_text(raw: str) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(raw)
    parser.close()
    text = parser.get_text()
    if not text:
        return ""
    return html_lib.unescape(text)
    try:
        return _normalize_language(detect(sample))
    except Exception:
        return None


def _extract_srt_text(path: Path) -> str:
    lines: List[str] = []
    for line in path.read_text(errors="ignore").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.isdigit():
            continue
        if "-->" in stripped:
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _extract_vtt_text(path: Path) -> str:
    lines: List[str] = []
    skip_block = False
    for line in path.read_text(errors="ignore").splitlines():
        stripped = line.strip()
        if not stripped:
            skip_block = False
            continue
        upper = stripped.upper()
        if upper.startswith("WEBVTT"):
            continue
        if upper.startswith(("NOTE", "STYLE", "REGION")):
            skip_block = True
            continue
        if skip_block:
            continue
        if stripped.isdigit():
            continue
        if "-->" in stripped:
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _read_subtitle_text(path: Path) -> Optional[str]:
    ext = path.suffix.lower()
    if ext == ".srt":
        return _extract_srt_text(path)
    if ext == ".vtt":
        return _extract_vtt_text(path)
    return None


def _subtitle_quality_metrics(text: str) -> Dict[str, float]:
    cleaned = text.strip()
    chars = len(cleaned)
    words = len([item for item in re.split(r"\s+", cleaned) if item]) if cleaned else 0
    alnum = sum(1 for ch in cleaned if ch.isalnum())
    non_space = sum(1 for ch in cleaned if not ch.isspace())
    alnum_ratio = alnum / non_space if non_space else 0.0
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    repeat_ratio = 0.0
    if lines:
        counts = Counter(lines)
        repeat_ratio = max(counts.values()) / len(lines)
    return {
        "chars": float(chars),
        "words": float(words),
        "alnum_ratio": float(alnum_ratio),
        "repeat_line_ratio": float(repeat_ratio),
    }


def _subtitle_quality_ok(
    metrics: Dict[str, float],
    *,
    min_chars: int,
    quality_check: bool,
    min_words: int,
    min_alnum_ratio: float,
    max_repeat_line_ratio: float,
) -> Tuple[bool, str]:
    if min_chars > 0 and metrics.get("chars", 0) < min_chars:
        return False, "min_chars"
    if not quality_check:
        return True, ""
    if min_words > 0 and metrics.get("words", 0) < min_words:
        return False, "min_words"
    if min_alnum_ratio > 0 and metrics.get("alnum_ratio", 0.0) < min_alnum_ratio:
        return False, "min_alnum_ratio"
    if max_repeat_line_ratio > 0 and metrics.get("repeat_line_ratio", 0.0) > max_repeat_line_ratio:
        return False, "repeat_line_ratio"
    return True, ""


def _normalize_audit_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _audit_similarity(subtitle_text: str, asr_text: str) -> Tuple[float, float, int, int]:
    sub_norm = _normalize_audit_text(subtitle_text)
    asr_norm = _normalize_audit_text(asr_text)
    if not sub_norm or not asr_norm:
        return 0.0, 0.0, len(sub_norm), len(asr_norm)
    # Disable autojunk to avoid false mismatches on long, repetitive subtitles.
    ratio = difflib.SequenceMatcher(None, sub_norm, asr_norm, autojunk=False).ratio()
    sub_tokens = set(re.findall(r"\w+", sub_norm))
    asr_tokens = set(re.findall(r"\w+", asr_norm))
    overlap = len(sub_tokens & asr_tokens) / max(1, len(sub_tokens))
    return ratio, overlap, len(sub_norm), len(asr_norm)


def _subtitle_candidates_for_media(path: Path) -> List[Path]:
    candidates: List[Path] = []
    for ext in SUBTITLE_EXT:
        candidates.append(path.with_suffix(ext))
        for suffix in SUBTITLE_SUFFIXES:
            candidates.append(path.with_name(f"{path.stem}{suffix}{ext}"))
        candidates.extend(path.parent.glob(f"{path.stem}*{ext}"))
    unique: List[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate.resolve())
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def _subtitle_language_hint(candidate: Path, base_stem: str) -> Optional[str]:
    stem = candidate.stem
    if not stem.startswith(base_stem):
        return None
    tail = stem[len(base_stem):].lstrip("._-")
    if not tail:
        return None
    token = re.split(r"[._-]", tail, maxsplit=1)[0]
    if not token.isalpha():
        return None
    if not (2 <= len(token) <= 3):
        return None
    return token.lower()


def _pick_subtitle_for_media(
    path: Path,
    min_chars: int,
    language_hint: Optional[str],
    *,
    quality_check: bool,
    min_words: int,
    min_alnum_ratio: float,
    max_repeat_line_ratio: float,
) -> Tuple[Optional[Path], Optional[str], Optional[str], Optional[Dict[str, float]], bool]:
    best_path: Optional[Path] = None
    best_text: Optional[str] = None
    best_lang: Optional[str] = None
    best_metrics: Optional[Dict[str, float]] = None
    rejected_for_quality = False
    prefer_lang = _normalize_language(language_hint) if language_hint else None
    for candidate in _subtitle_candidates_for_media(path):
        if not candidate.exists():
            continue
        text = _read_subtitle_text(candidate)
        if not text:
            continue
        metrics = _subtitle_quality_metrics(text)
        ok, _reason = _subtitle_quality_ok(
            metrics,
            min_chars=min_chars,
            quality_check=quality_check,
            min_words=min_words,
            min_alnum_ratio=min_alnum_ratio,
            max_repeat_line_ratio=max_repeat_line_ratio,
        )
        if not ok:
            rejected_for_quality = True
            continue
        candidate_lang = _subtitle_language_hint(candidate, path.stem)
        if prefer_lang and candidate_lang and candidate_lang != prefer_lang:
            continue
        if best_text is None:
            best_text = text
            best_path = candidate
            best_lang = candidate_lang
            best_metrics = metrics
            continue
        if prefer_lang and candidate_lang == prefer_lang and best_lang != prefer_lang:
            best_text = text
            best_path = candidate
            best_lang = candidate_lang
            best_metrics = metrics
            continue
        if len(text) > len(best_text):
            best_text = text
            best_path = candidate
            best_lang = candidate_lang
            best_metrics = metrics
    return best_path, best_text, best_lang, best_metrics, rejected_for_quality


class Transcriber:
    def __init__(
        self,
        engine: str,
        model_name: str,
        language: Optional[str],
        device: str,
        *,
        fw_batch_size: int = 0,
        fw_beam_size: int = 0,
        fw_compute_type: str = "",
        fw_cpu_threads: int = 0,
        fw_vad_filter: bool = False,
    ) -> None:
        self.engine = engine
        self.model_name = model_name
        self.language = language
        self.device = device
        self.fw_batch_size = fw_batch_size
        self.fw_beam_size = fw_beam_size
        self.fw_compute_type = fw_compute_type
        self.fw_cpu_threads = fw_cpu_threads
        self.fw_vad_filter = fw_vad_filter
        self._model = None
        self._impl = None
        self._fw_arg_warning_printed = False
        self._resolved_fw_compute_type: Optional[str] = None
        self._fw_allowed_args: Optional[set[str]] = None
        self._fw_supports_batch_size: Optional[bool] = None
        self._fw_supports_kwargs = False

    def transcribe(self, audio_path: Path) -> str:
        self._ensure_model()
        if self.engine == "vosk":
            return self._transcribe_vosk(audio_path)
        if self.engine == "faster-whisper":
            return self._transcribe_faster_whisper(audio_path)
        if self.engine == "whisper":
            return self._transcribe_whisper(audio_path)
        raise RuntimeError(f"Unsupported transcribe engine: {self.engine}")

    def runtime_metadata(self) -> tuple[Optional[str], Optional[str]]:
        """Return the backend device and compute type used by the loaded model."""
        backend = getattr(self._model, "model", None)
        runtime_device = getattr(backend, "device", None)
        runtime_compute_type = getattr(backend, "compute_type", None)
        if runtime_device is None and self.engine in {"faster-whisper", "whisper"}:
            runtime_device = self.device
        if runtime_compute_type is None:
            runtime_compute_type = self._resolved_fw_compute_type
        return (
            str(runtime_device) if runtime_device is not None else None,
            str(runtime_compute_type) if runtime_compute_type is not None else None,
        )

    def _ensure_model(self) -> None:
        if self._model is not None:
            return

        engine = self.engine
        if self.device in {"cuda", "auto"} and engine in {"auto", "faster-whisper", "whisper"}:
            _ensure_cuda_libs()
        if engine == "auto":
            try:
                import faster_whisper  # noqa: F401

                engine = "faster-whisper"
            except Exception:
                try:
                    import whisper  # noqa: F401

                    if not hasattr(whisper, "load_model"):
                        raise RuntimeError("Invalid whisper package detected.")
                    engine = "whisper"
                except Exception as exc:
                    raise RuntimeError("No transcription engine available.") from exc
        self.engine = engine

        if engine == "vosk":
            import vosk

            model_path = Path(self.model_name)
            if not model_path.exists():
                env_path = os.environ.get("VOSK_MODEL_PATH")
                if env_path:
                    model_path = Path(env_path)

            if not model_path.exists():
                raise RuntimeError(
                    "Vosk model not found. Set --model to a Vosk model directory "
                    "or define VOSK_MODEL_PATH."
                )

            self._model = vosk.Model(str(model_path))
        elif engine == "faster-whisper":
            from faster_whisper import WhisperModel

            device = None if self.device == "auto" else self.device
            compute_type = (self.fw_compute_type or "").strip()
            if not compute_type:
                compute_type = "int8"
                if device and device != "cpu":
                    compute_type = "float32"
            self._resolved_fw_compute_type = compute_type
            kwargs = {}
            if self.fw_cpu_threads > 0:
                kwargs["cpu_threads"] = self.fw_cpu_threads
            self._model = WhisperModel(
                self.model_name,
                device=device or "cpu",
                compute_type=compute_type,
                **kwargs,
            )
            try:
                signature = inspect.signature(self._model.transcribe)
                params = signature.parameters
                self._fw_supports_kwargs = any(
                    param.kind == inspect.Parameter.VAR_KEYWORD for param in params.values()
                )
                if not self._fw_supports_kwargs:
                    self._fw_allowed_args = set(params.keys())
                self._fw_supports_batch_size = "batch_size" in params or self._fw_supports_kwargs
            except (TypeError, ValueError):
                self._fw_supports_batch_size = True
                self._fw_allowed_args = None
                self._fw_supports_kwargs = False
        elif engine == "whisper":
            import whisper

            device = None if self.device == "auto" else self.device
            if not hasattr(whisper, "load_model"):
                raise RuntimeError("Invalid whisper package detected.")
            self._model = whisper.load_model(self.model_name, device=device)
        else:
            raise RuntimeError(f"Unsupported transcribe engine: {engine}")

    def _transcribe_faster_whisper(self, audio_path: Path) -> str:
        kwargs: Dict[str, Any] = {"language": self.language}
        if self.fw_batch_size > 0 and self._fw_supports_batch_size is not False:
            kwargs["batch_size"] = self.fw_batch_size
        elif self.fw_batch_size > 0 and self._fw_supports_batch_size is False:
            if not self._fw_arg_warning_printed:
                log_level = os.environ.get("CHAPPIE_LOG_LEVEL", "INFO").upper()
                if log_level in {"DEBUG", "TRACE"}:
                    print(
                        "[Transcribe] faster-whisper batch_size unsupported; skipping.",
                        file=sys.stderr,
                    )
                self._fw_arg_warning_printed = True
        if self.fw_beam_size > 0:
            kwargs["beam_size"] = self.fw_beam_size
        if self.fw_vad_filter:
            kwargs["vad_filter"] = True
        if self._fw_allowed_args is not None and not self._fw_supports_kwargs:
            filtered = {key: value for key, value in kwargs.items() if key in self._fw_allowed_args}
            dropped = set(kwargs) - set(filtered)
            if dropped and not self._fw_arg_warning_printed:
                log_level = os.environ.get("CHAPPIE_LOG_LEVEL", "INFO").upper()
                if log_level in {"DEBUG", "TRACE"}:
                    dropped_list = ", ".join(sorted(dropped))
                    print(
                        f"[Transcribe] faster-whisper ignores unsupported args: {dropped_list}",
                        file=sys.stderr,
                    )
                self._fw_arg_warning_printed = True
            kwargs = filtered
        segments, _ = self._model.transcribe(str(audio_path), **kwargs)
        parts = []
        for segment in segments:
            text = segment.text.strip()
            if text:
                parts.append(text)
        return " ".join(parts).strip()

    def _transcribe_whisper(self, audio_path: Path) -> str:
        result = self._model.transcribe(str(audio_path), language=self.language)
        return (result.get("text") or "").strip()

    def _transcribe_vosk(self, audio_path: Path) -> str:
        import json as jsonlib
        import vosk

        texts = []
        with wave.open(str(audio_path), "rb") as wf:
            if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
                raise RuntimeError("Vosk requires mono PCM WAV. Convert with ffmpeg.")

            rec = vosk.KaldiRecognizer(self._model, wf.getframerate())
            while True:
                data = wf.readframes(4000)
                if not data:
                    break
                if rec.AcceptWaveform(data):
                    result = jsonlib.loads(rec.Result())
                    text = result.get("text", "").strip()
                    if text:
                        texts.append(text)

            final = jsonlib.loads(rec.FinalResult())
            final_text = final.get("text", "").strip()
            if final_text:
                texts.append(final_text)

        return " ".join(texts).strip()


def load_jsonl(path: Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def ensure_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found in PATH.")
    return ffmpeg


def _probe_media_audio(path: Path) -> Tuple[bool, Optional[str]]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return True, None
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_type",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        detail = stderr.splitlines()[-1] if stderr else "ffprobe failed"
        return False, detail
    try:
        payload = json.loads(result.stdout or "{}")
    except Exception:
        payload = {}
    streams = payload.get("streams") if isinstance(payload, dict) else None
    if not streams:
        return False, "no audio stream"
    return True, None


class MediaSkipError(RuntimeError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _run_ffmpeg(cmd: List[str]) -> None:
    result = subprocess.run(
        cmd,
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    if result.returncode == 0:
        return
    stderr = (result.stderr or "").strip()
    if stderr:
        tail = stderr.splitlines()[-6:]
        detail = "\n".join(tail)
    else:
        detail = f"ffmpeg exit status {result.returncode}"
    raise RuntimeError(detail)


def extract_audio(path: Path, *, duration: Optional[int]) -> Path:
    ok, reason = _probe_media_audio(path)
    if not ok:
        raise MediaSkipError(reason or "ffprobe failed")
    ffmpeg = ensure_ffmpeg()
    temp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    temp.close()
    output = Path(temp.name)
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(path)]
    if duration and duration > 0:
        cmd.extend(["-t", str(duration)])
    cmd.extend(
        [
            "-ac",
            "1",
            "-ar",
            "16000",
            str(output),
        ]
    )
    try:
        _run_ffmpeg(cmd)
    except Exception:
        output.unlink(missing_ok=True)
        fallback = [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-fflags",
            "+genpts",
            "-err_detect",
            "ignore_err",
            "-i",
            str(path),
            "-vn",
            "-sn",
            "-dn",
        ]
        if duration and duration > 0:
            fallback.extend(["-t", str(duration)])
        fallback.extend(
            [
                "-ac",
                "1",
                "-ar",
                "16000",
                str(output),
            ]
        )
        try:
            _run_ffmpeg(fallback)
        except Exception as fallback_exc:
            raise MediaSkipError(f"ffmpeg failed: {fallback_exc}") from fallback_exc
    return output


def _strip_ocr_skipped_lines(text: Optional[str]) -> tuple[Optional[str], bool]:
    if not text:
        return None, False
    kept = []
    skipped = 0
    for line in text.splitlines():
        stripped = line.strip().lstrip("\ufeff")
        if not stripped:
            continue
        if "ocr skipped" in stripped.lower():
            skipped += 1
            continue
        kept.append(stripped)
    cleaned = "\n".join(kept).strip()
    skipped_only = skipped > 0 and not cleaned
    return (cleaned or None), skipped_only


def ocr_pdf_tesseract(
    path: Path,
    lang: str,
    *,
    force_ocr: bool = False,
    extra_args: Optional[List[str]] = None,
) -> tuple[Optional[str], bool]:
    ocrmypdf = shutil.which("ocrmypdf")
    if not ocrmypdf:
        raise RuntimeError("ocrmypdf not found in PATH.")

    with tempfile.TemporaryDirectory() as tmpdir:
        sidecar = Path(tmpdir) / "sidecar.txt"
        out_pdf = Path(tmpdir) / "ocr.pdf"
        cmd = [
            ocrmypdf,
            "--force-ocr" if force_ocr else "--skip-text",
            "--sidecar",
            str(sidecar),
            "--language",
            lang,
        ]
        if extra_args:
            cmd.extend(extra_args)
        cmd.extend(
            [
            str(path),
            str(out_pdf),
            ]
        )
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            return None, False
        if out_pdf.exists():
            merged = extract_pdf_text(out_pdf)
            if merged:
                return merged, False
        if not sidecar.exists():
            return None, False
        raw_text = sidecar.read_text(encoding="utf-8", errors="ignore")
        cleaned, skipped_only = _strip_ocr_skipped_lines(raw_text)
        return cleaned, skipped_only


def _looks_like_ocr_skipped(text: Optional[str]) -> bool:
    if not text:
        return False
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        stripped = stripped.lstrip("\ufeff")
        lines.append(stripped)
    if not lines:
        return False
    return all("ocr skipped" in line.lower() for line in lines)


_looks_like_garbage_transcript = looks_like_garbage_transcript


def _map_easyocr_langs(raw: str) -> list[str]:
    if not raw:
        return ["en"]
    mapping = {
        "eng": "en",
        "deu": "de",
        "fra": "fr",
        "spa": "es",
        "ita": "it",
        "por": "pt",
        "nld": "nl",
        "pol": "pl",
        "ces": "cs",
        "dan": "da",
        "fin": "fi",
        "swe": "sv",
        "nor": "no",
        "tur": "tr",
        "rus": "ru",
        "ukr": "uk",
        "jpn": "ja",
        "kor": "ko",
        "chi_sim": "ch_sim",
        "chi_tra": "ch_tra",
    }
    parts = [p.strip() for p in raw.replace(",", "+").split("+") if p.strip()]
    langs = []
    for part in parts:
        key = part.lower()
        if key in mapping:
            langs.append(mapping[key])
        elif len(key) >= 2:
            langs.append(key[:2])
    return sorted(set(langs)) or ["en"]


def _alpha_ratio(text: Optional[str]) -> float:
    if not text:
        return 0.0
    alpha = sum(1 for ch in text if ch.isalpha())
    total = max(1, len(text))
    return alpha / total


def _detect_lang(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    try:
        from langdetect import detect  # type: ignore
    except Exception:
        return None
    try:
        return detect(text)
    except Exception:
        return None


def _map_tesseract_lang(code: Optional[str]) -> Optional[str]:
    if not code:
        return None
    mapping = {
        "en": "eng",
        "de": "deu",
        "fr": "fra",
        "es": "spa",
        "it": "ita",
        "pt": "por",
        "nl": "nld",
        "pl": "pol",
        "cs": "ces",
        "da": "dan",
        "fi": "fin",
        "sv": "swe",
        "no": "nor",
        "tr": "tur",
        "ru": "rus",
        "uk": "ukr",
        "ja": "jpn",
        "ko": "kor",
        "zh": "chi_sim",
    }
    return mapping.get(code.lower(), None)


_LIGATURE_MAP = {
    "ﬀ": "ff",
    "ﬁ": "fi",
    "ﬂ": "fl",
    "ﬃ": "ffi",
    "ﬄ": "ffl",
    "ﬅ": "ft",
    "ﬆ": "st",
}


def _is_private_use(char: str) -> bool:
    code = ord(char)
    return (
        0xE000 <= code <= 0xF8FF
        or 0xF0000 <= code <= 0xFFFFD
        or 0x100000 <= code <= 0x10FFFD
    )


def normalize_pdf_text(text: Optional[str]) -> Optional[str]:
    if not text:
        return text
    if not any(ch in text for ch in _LIGATURE_MAP) and not any(_is_private_use(ch) for ch in text):
        return text
    output: List[str] = []
    for ch in text:
        if _is_private_use(ch):
            output.append(" ")
            continue
        output.append(_LIGATURE_MAP.get(ch, ch))
    cleaned = "".join(output)
    return cleaned


def ocr_pdf_easyocr(path: Path, lang: str, use_gpu: bool) -> Optional[str]:
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise RuntimeError("pdftoppm not found in PATH.")
    try:
        import easyocr
    except Exception as exc:
        raise RuntimeError("easyocr is not installed. Install it to use --ocr-engine easyocr.") from exc

    try:
        import torch

        use_gpu = bool(use_gpu and torch.cuda.is_available())
    except Exception:
        use_gpu = False

    languages = _map_easyocr_langs(lang)
    reader = easyocr.Reader(languages, gpu=use_gpu)
    texts: list[str] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        prefix = Path(tmpdir) / "page"
        cmd = [pdftoppm, "-r", "200", "-png", str(path), str(prefix)]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pages = sorted(Path(tmpdir).glob("page-*.png"))
        if not pages:
            return None
        for page in pages:
            result = reader.readtext(str(page), detail=0, paragraph=True)
            if result:
                texts.append("\n".join(result))
    text = "\n\n".join(texts).strip()
    return text or None


def extract_pdf_text(path: Path) -> Optional[str]:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return None
    try:
        result = subprocess.run(
            [pdftotext, "-layout", "-enc", "UTF-8", str(path), "-"],
            check=False,
            capture_output=True,
            text=True,
        )
    except Exception:
        return None
    if result.returncode != 0:
        return None
    text = (result.stdout or "").strip()
    return text or None


def _parse_pdfimages_list(raw: str) -> List[Dict[str, Optional[int]]]:
    entries: List[Dict[str, Optional[int]]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        lower = line.lower()
        if lower.startswith("page") or set(line) == {"-"}:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        try:
            page = int(parts[0])
        except ValueError:
            continue
        width = None
        height = None
        if len(parts) >= 5:
            try:
                width = int(parts[3])
                height = int(parts[4])
            except ValueError:
                width = None
                height = None
        entries.append({"page": page, "width": width, "height": height})
    return entries


def _safe_pdf_image_dir(root: Path, source: Path) -> Path:
    stem = source.stem or "pdf"
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_"}) else "_" for ch in stem).strip("_")
    if not safe:
        safe = "pdf"
    digest = hashlib.sha1(str(source).encode("utf-8")).hexdigest()[:8]
    return root / f"{safe}_{digest}"


def _page_number_from_name(name: str) -> Optional[int]:
    stem = Path(name).stem
    parts = stem.rsplit("-", 1)
    if len(parts) != 2:
        return None
    try:
        return int(parts[1])
    except ValueError:
        return None


def _build_pdf_image_results(images: List[Path]) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for idx, image_path in enumerate(sorted(images), start=1):
        page = _page_number_from_name(image_path.name) or idx
        placeholder = f"[PDF_IMAGE page={page} file={image_path.name}]"
        results.append(
            {
                "path": str(image_path),
                "placeholder": placeholder,
                "page": page,
                "index": idx,
            }
        )
    return results


def _extract_pdf_page_images(path: Path, output_root: Path) -> List[Dict[str, Any]]:
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise RuntimeError("pdftoppm not found in PATH.")
    output_root.mkdir(parents=True, exist_ok=True)
    image_dir = _safe_pdf_image_dir(output_root, path)
    image_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(image_dir.glob("page-*.png"))
    if existing:
        return _build_pdf_image_results(existing)
    prefix = image_dir / "page"
    try:
        subprocess.run(
            [pdftoppm, "-png", "-r", "150", str(path), str(prefix)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return []
    images = sorted(image_dir.glob("page-*.png"))
    return _build_pdf_image_results(images)


def _extract_pdf_images(path: Path, output_root: Path) -> List[Dict[str, Any]]:
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        return _extract_pdf_page_images(path, output_root)
    pdfimages = shutil.which("pdfimages")
    if not pdfimages:
        raise RuntimeError("pdfimages not found in PATH.")
    output_root.mkdir(parents=True, exist_ok=True)
    image_dir = _safe_pdf_image_dir(output_root, path)
    image_dir.mkdir(parents=True, exist_ok=True)
    prefix = image_dir / "img"
    entries: List[Dict[str, Optional[int]]] = []
    try:
        result = subprocess.run(
            [pdfimages, "-list", str(path)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.stdout:
            entries = _parse_pdfimages_list(result.stdout)
    except Exception:
        entries = []
    try:
        subprocess.run(
            [pdfimages, "-png", str(path), str(prefix)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return []
    images = sorted(image_dir.glob("img-*.png"))
    if not images:
        return []
    candidates: List[Dict[str, Any]] = []
    for idx, image_path in enumerate(images, start=1):
        meta = entries[idx - 1] if idx - 1 < len(entries) else {}
        page = meta.get("page")
        width = meta.get("width")
        height = meta.get("height")
        area = (width or 0) * (height or 0)
        try:
            size = image_path.stat().st_size
        except OSError:
            size = 0
        score = area if area > 0 else size
        candidates.append(
            {
                "path": image_path,
                "page": page,
                "score": score,
            }
        )

    best_by_page: Dict[Optional[int], Dict[str, Any]] = {}
    keep: List[Dict[str, Any]] = []
    for item in candidates:
        page = item["page"]
        if page is None:
            keep.append(item)
            continue
        current = best_by_page.get(page)
        if not current or item["score"] > current["score"]:
            best_by_page[page] = item
    keep.extend(best_by_page.values())

    keep_paths = {item["path"] for item in keep}
    for item in candidates:
        image_path = item["path"]
        if image_path not in keep_paths:
            image_path.unlink(missing_ok=True)

    keep_sorted = sorted(
        keep,
        key=lambda item: (
            item.get("page") if item.get("page") is not None else 1_000_000,
            str(item["path"]),
        ),
    )
    results: List[Dict[str, Any]] = []
    for idx, item in enumerate(keep_sorted, start=1):
        image_path = item["path"]
        page = item.get("page")
        if page is None:
            placeholder = f"[PDF_IMAGE file={image_path.name}]"
        else:
            placeholder = f"[PDF_IMAGE page={page} file={image_path.name}]"
        results.append(
            {
                "path": str(image_path),
                "placeholder": placeholder,
                "page": page,
                "index": idx,
            }
        )
    return results


def _render_pdf_placeholders(images: List[Dict[str, Any]]) -> str:
    if not images:
        return ""
    lines = ["[PDF_IMAGES]"]
    for item in images:
        placeholder = item.get("placeholder")
        if placeholder:
            lines.append(str(placeholder))
    return "\n".join(lines)


def _safe_output_name(path: Path) -> str:
    stem = path.stem or path.name or "source"
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_"}) else "_" for ch in stem).strip("_")
    if not safe:
        safe = "source"
    digest = hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:12]
    return f"{safe}_{digest}.jsonl"


def _safe_path_part(value: str) -> str:
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_", "."}) else "_" for ch in value).strip("_")
    return safe or "part"


def _compute_common_root(input_path: Path) -> Optional[Path]:
    common: Optional[str] = None
    with input_path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except Exception:
                continue
            path_value = entry.get("path") or entry.get("source_path") or entry.get("name")
            if not path_value:
                continue
            path = Path(str(path_value)).expanduser()
            if not path.is_absolute():
                path = (input_path.parent / path).resolve()
            try:
                path_str = str(path.resolve())
            except Exception:
                path_str = str(path)
            common = path_str if common is None else os.path.commonpath([common, path_str])
    if not common:
        return None
    return Path(common)


def _per_file_output_path(
    *,
    output_dir: Path,
    source_path: Path,
    relative_path: Optional[str],
    common_root: Optional[Path],
) -> Path:
    rel: Optional[Path] = None
    if relative_path:
        rel = Path(relative_path)
    elif common_root:
        try:
            rel = source_path.resolve().relative_to(common_root)
        except Exception:
            rel = None
    if rel:
        parent_parts = [_safe_path_part(part) for part in rel.parent.parts if part not in {"", os.sep}]
        stem = _safe_path_part(rel.stem or source_path.stem or source_path.name)
        target_dir = output_dir.joinpath(*parent_parts) if parent_parts else output_dir
        return target_dir / f"{stem}.jsonl"
    return output_dir / _safe_output_name(source_path)


def _split_text(text: str, max_chars: int) -> List[str]:
    if max_chars <= 0 or len(text) <= max_chars:
        return [text]
    chunks: List[str] = []
    cursor = 0
    length = len(text)
    while cursor < length:
        end = min(cursor + max_chars, length)
        if end < length:
            window_start = max(cursor, end - 200)
            cut = text.rfind("\n", window_start, end)
            if cut == -1:
                cut = text.rfind(" ", window_start, end)
            if cut > cursor:
                end = cut
        chunk = text[cursor:end].strip()
        if chunk:
            chunks.append(chunk)
        cursor = end
        while cursor < length and text[cursor].isspace():
            cursor += 1
    return chunks or [text]


def main() -> None:
    args = parse_args()
    if args.ocr_tessdata_prefix:
        os.environ["TESSDATA_PREFIX"] = str(Path(args.ocr_tessdata_prefix).expanduser())
    input_path = Path(args.input)
    output_path = Path(args.output)
    if not input_path.exists():
        raise FileNotFoundError(input_path)

    output_mode = args.output_mode
    output_dir: Optional[Path] = None
    common_root: Optional[Path] = None
    if output_mode == "per-file":
        if args.output_dir:
            output_dir = Path(args.output_dir).expanduser()
        else:
            output_dir = output_path.parent / "transcribed_text"
        output_dir.mkdir(parents=True, exist_ok=True)
        common_root = _compute_common_root(input_path)

    processed_paths = set()
    if output_mode == "single" and args.resume and output_path.exists():
        for item in load_jsonl(output_path):
            path = item.get("path")
            if path:
                processed_paths.add(path)

    denylist_path = Path(args.denylist_path).expanduser() if args.denylist_path else None
    deny_patterns: List[str] = []
    deny_seen: set[str] = set()
    if denylist_path:
        deny_patterns, deny_seen = _load_denylist(denylist_path)

    language_map = _load_language_map(args.language_map)
    router = LanguageRouter(language_map, default_engine=args.engine, default_model=args.model)
    detector = None
    if args.auto_language:
        detector = LanguageDetector(
            model_name=args.language_detect_model,
            device=args.device,
            sample_seconds=args.language_detect_seconds,
        )

    transcribers: Dict[Tuple[Any, ...], Transcriber] = {}
    pdf_images_root: Optional[Path] = None
    if args.pdf_images:
        if args.pdf_images_dir:
            pdf_images_root = Path(args.pdf_images_dir).expanduser()
        else:
            pdf_images_root = output_path.parent / "pdf_images"

    def get_transcriber(
        engine: str,
        model: str,
        language: Optional[str],
        *,
        fw_compute_type_override: Optional[str] = None,
    ) -> Transcriber:
        fw_compute_type = (
            fw_compute_type_override
            if fw_compute_type_override is not None
            else args.faster_whisper_compute_type
        )
        key = (
            engine,
            model,
            language,
            args.device,
            args.faster_whisper_batch_size,
            args.faster_whisper_beam_size,
            fw_compute_type,
            args.faster_whisper_cpu_threads,
            args.faster_whisper_vad_filter,
        )
        if key not in transcribers:
            transcribers[key] = Transcriber(
                engine=engine,
                model_name=model,
                language=language,
                device=args.device,
                fw_batch_size=args.faster_whisper_batch_size,
                fw_beam_size=args.faster_whisper_beam_size,
                fw_compute_type=fw_compute_type or "",
                fw_cpu_threads=args.faster_whisper_cpu_threads,
                fw_vad_filter=args.faster_whisper_vad_filter,
            )
        return transcribers[key]

    def _transcribe_audio(
        audio_path: Path,
        engine: str,
        model: str,
        language: Optional[str],
        *,
        fw_compute_type_override: Optional[str] = None,
    ) -> tuple[str, str, str, Optional[str], Optional[str]]:
        transcriber = get_transcriber(
            engine,
            model,
            language,
            fw_compute_type_override=fw_compute_type_override,
        )
        text = transcriber.transcribe(audio_path)
        runtime_device, runtime_compute_type = transcriber.runtime_metadata()
        return (
            text,
            transcriber.engine,
            transcriber.model_name,
            runtime_device,
            runtime_compute_type,
        )

    def _transcribe_with_fallback(
        audio_path: Path,
        engine: str,
        model: str,
        language: Optional[str],
        source: Path,
    ) -> tuple[Optional[str], str, str, Optional[str], Optional[str]]:
        text, used_engine, used_model, used_device, used_compute_type = _transcribe_audio(
            audio_path,
            engine,
            model,
            language,
        )
        if not _looks_like_garbage_transcript(text):
            return text, used_engine, used_model, used_device, used_compute_type
        if used_engine == "faster-whisper":
            compute_type = (used_compute_type or "").strip().lower()
            if args.device != "cpu" and compute_type != "float32":
                try:
                    print(
                        f"[Transcribe] Suspect output for {source}. Retrying with faster-whisper float32.",
                        file=sys.stderr,
                    )
                    alt_text, alt_engine, alt_model, alt_device, alt_compute_type = _transcribe_audio(
                        audio_path,
                        used_engine,
                        model,
                        language,
                        fw_compute_type_override="float32",
                    )
                    if not _looks_like_garbage_transcript(alt_text):
                        return alt_text, alt_engine, alt_model, alt_device, alt_compute_type
                except Exception as exc:
                    print(
                        f"[Transcribe] Float32 retry failed for {source}: {exc}",
                        file=sys.stderr,
                    )
        fallback = None
        if used_engine == "faster-whisper":
            fallback = "whisper"
        elif used_engine == "whisper":
            fallback = "faster-whisper"
        if fallback:
            try:
                print(
                    f"[Transcribe] Suspect output for {source}. Retrying with {fallback}.",
                    file=sys.stderr,
                )
                alt_text, alt_engine, alt_model, alt_device, alt_compute_type = _transcribe_audio(
                    audio_path,
                    fallback,
                    model,
                    language,
                )
                if not _looks_like_garbage_transcript(alt_text):
                    return alt_text, alt_engine, alt_model, alt_device, alt_compute_type
            except Exception as exc:
                print(
                    f"[Transcribe] Fallback failed for {source}: {exc}",
                    file=sys.stderr,
                )
        print(f"[Transcribe] Dropped garbled transcript for {source}.", file=sys.stderr)
        return None, used_engine, used_model, used_device, used_compute_type

    written = 0
    skipped = 0
    denied = 0
    denylist_added = 0
    subtitle_used = 0
    subtitle_missing = 0
    subtitle_quality_failed = 0
    subtitle_audit_count = 0
    subtitle_audit_flagged = 0
    subtitle_audit_fallback_used = 0
    subtitle_audit_fallback_failed = 0

    subtitle_policy = (args.subtitle_policy or "off").strip().lower()
    if subtitle_policy == "off" and args.prefer_subtitles:
        subtitle_policy = "prefer"

    subtitle_missing_path: Optional[Path] = None
    if args.subtitle_missing_path:
        subtitle_missing_path = Path(args.subtitle_missing_path).expanduser()
    elif subtitle_policy == "require":
        subtitle_missing_path = output_path.with_name("subtitle_missing.jsonl")

    subtitle_audit_path: Optional[Path] = None
    if args.subtitle_audit_output:
        subtitle_audit_path = Path(args.subtitle_audit_output).expanduser()
    elif args.subtitle_audit:
        subtitle_audit_path = output_path.with_name("subtitle_audit.jsonl")

    missing_handle = None
    audit_handle = None
    if subtitle_missing_path:
        missing_mode = "a" if args.resume and subtitle_missing_path.exists() else "w"
        subtitle_missing_path.parent.mkdir(parents=True, exist_ok=True)
        missing_handle = subtitle_missing_path.open(missing_mode, encoding="utf-8")
    if subtitle_audit_path:
        audit_mode = "a" if args.resume and subtitle_audit_path.exists() else "w"
        subtitle_audit_path.parent.mkdir(parents=True, exist_ok=True)
        audit_handle = subtitle_audit_path.open(audit_mode, encoding="utf-8")

    mode = "a" if args.resume and output_mode == "single" and output_path.exists() else "w"
    output_handle = output_path.open(mode, encoding="utf-8") if output_mode == "single" else None
    try:
        for item in load_jsonl(input_path):
            raw_path = item.get("path") or ""
            path = Path(raw_path)
            if not path.exists():
                skipped += 1
                continue
            if str(path) in processed_paths:
                continue
            if deny_patterns and _matches_denylist(path, path.name, deny_patterns):
                skipped += 1
                denied += 1
                print(f"[Transcribe] Skipping denylisted file: {path}", file=sys.stderr)
                continue

            per_file_path: Optional[Path] = None
            if output_mode == "per-file" and output_dir:
                relative_path = item.get("relative_path")
                per_file_path = _per_file_output_path(
                    output_dir=output_dir,
                    source_path=path,
                    relative_path=str(relative_path) if relative_path else None,
                    common_root=common_root,
                )
                if args.resume and per_file_path.exists():
                    continue

            ext = path.suffix.lower()
            text: Optional[str] = None
            entry_type: Optional[str] = None
            tmp_audio: Optional[Path] = None
            audit_audio: Optional[Path] = None
            detected_language: Optional[str] = None
            images: List[Dict[str, Any]] = []
            language_hint = item.get("language") or args.language
            engine: Optional[str] = None
            model: Optional[str] = None
            runtime_device: Optional[str] = None
            runtime_compute_type: Optional[str] = None
            subtitle_path: Optional[Path] = None
            subtitle_lang: Optional[str] = None
            subtitle_metrics: Optional[Dict[str, float]] = None
            subtitle_audit_similarity: Optional[float] = None
            subtitle_audit_flagged_item = False
            subtitle_audit_fallback_item = False

            try:
                if ext in VIDEO_EXT:
                    if subtitle_policy in {"prefer", "require"}:
                        (
                            subtitle_path,
                            subtitle_text,
                            subtitle_lang,
                            subtitle_metrics,
                            rejected_for_quality,
                        ) = _pick_subtitle_for_media(
                            path,
                            max(0, args.subtitle_min_chars),
                            language_hint,
                            quality_check=args.subtitle_quality_check,
                            min_words=max(0, args.subtitle_min_words),
                            min_alnum_ratio=max(0.0, args.subtitle_min_alnum_ratio),
                            max_repeat_line_ratio=max(0.0, args.subtitle_max_repeat_line_ratio),
                        )
                        if subtitle_text:
                            text = subtitle_text
                            entry_type = f"subtitle_{subtitle_path.suffix.lstrip('.')}"
                            engine = "subtitle"
                            subtitle_used += 1
                            if detector and not language_hint:
                                detected_language = _detect_language_from_text(text)
                                language_hint = detected_language or args.language
                            if args.subtitle_audit:
                                try:
                                    if detector and not language_hint:
                                        detected_language = detector.detect(path)
                                        language_hint = detected_language or args.language
                                    route = router.resolve(language_hint)
                                    audit_engine = route["engine"] or args.engine
                                    audit_model = route["model"] or args.model
                                    audit_language = route["language"] or language_hint
                                    audit_audio = extract_audio(path, duration=None)
                                    (
                                        audit_text,
                                        audit_engine,
                                        audit_model,
                                        audit_device,
                                        audit_compute_type,
                                    ) = _transcribe_with_fallback(
                                        audit_audio,
                                        audit_engine,
                                        audit_model,
                                        audit_language,
                                        path,
                                    )
                                    subtitle_audit_count += 1
                                    audit_record = {
                                        "path": str(path),
                                        "name": path.name,
                                        "subtitle_path": str(subtitle_path),
                                        "subtitle_language": subtitle_lang,
                                        "engine": audit_engine,
                                        "model": audit_model,
                                    }
                                    if audit_device:
                                        audit_record["device"] = audit_device
                                    if audit_compute_type:
                                        audit_record["compute_type"] = audit_compute_type
                                    if audit_text:
                                        ratio, overlap, sub_len, asr_len = _audit_similarity(
                                            subtitle_text,
                                            audit_text,
                                        )
                                        flagged = ratio < args.subtitle_audit_threshold
                                        subtitle_audit_similarity = ratio
                                        subtitle_audit_flagged_item = flagged
                                        audit_record.update(
                                            {
                                                "similarity": ratio,
                                                "token_overlap": overlap,
                                                "subtitle_chars": sub_len,
                                                "asr_chars": asr_len,
                                                "flagged": flagged,
                                            }
                                        )
                                        if flagged:
                                            subtitle_audit_flagged += 1
                                            if args.subtitle_audit_fallback:
                                                text = audit_text
                                                entry_type = "audio_audit"
                                                engine = audit_engine
                                                model = audit_model
                                                subtitle_audit_fallback_used += 1
                                                subtitle_audit_fallback_item = True
                                    else:
                                        audit_record["error"] = "asr_failed"
                                        if args.subtitle_audit_fallback:
                                            subtitle_audit_fallback_failed += 1
                                    if audit_handle:
                                        audit_handle.write(
                                            json.dumps(audit_record, ensure_ascii=False) + "\n"
                                        )
                                except Exception as exc:
                                    print(
                                        f"[Transcribe] Subtitle audit failed for {path}: {exc}",
                                        file=sys.stderr,
                                    )
                        else:
                            reason = "subtitle_missing"
                            if rejected_for_quality:
                                reason = "subtitle_quality_failed"
                                subtitle_quality_failed += 1
                            else:
                                subtitle_missing += 1
                            if missing_handle:
                                missing_handle.write(
                                    json.dumps(
                                        {
                                            "path": str(path),
                                            "name": path.name,
                                            "reason": reason,
                                            "policy": subtitle_policy,
                                            "language_hint": language_hint,
                                        },
                                        ensure_ascii=False,
                                    )
                                    + "\n"
                                )
                            if subtitle_policy == "require":
                                skipped += 1
                                continue
                    if text is None:
                        if detector and not language_hint:
                            detected_language = detector.detect(path)
                            language_hint = detected_language or args.language
                        route = router.resolve(language_hint)
                        engine = route["engine"] or args.engine
                        model = route["model"] or args.model
                        language_hint = route["language"] or language_hint
                        tmp_audio = extract_audio(path, duration=None)
                        (
                            text,
                            engine,
                            model,
                            runtime_device,
                            runtime_compute_type,
                        ) = _transcribe_with_fallback(
                            tmp_audio,
                            engine,
                            model,
                            language_hint,
                            path,
                        )
                        if text is None:
                            skipped += 1
                            if denylist_path:
                                if _append_denylist(
                                    path,
                                    denylist_path,
                                    deny_patterns,
                                    deny_seen,
                                    "garbled transcript",
                                ):
                                    denylist_added += 1
                                    denied += 1
                            continue
                        entry_type = "video"
                elif ext in AUDIO_EXT:
                    if subtitle_policy in {"prefer", "require"}:
                        (
                            subtitle_path,
                            subtitle_text,
                            subtitle_lang,
                            subtitle_metrics,
                            rejected_for_quality,
                        ) = _pick_subtitle_for_media(
                            path,
                            max(0, args.subtitle_min_chars),
                            language_hint,
                            quality_check=args.subtitle_quality_check,
                            min_words=max(0, args.subtitle_min_words),
                            min_alnum_ratio=max(0.0, args.subtitle_min_alnum_ratio),
                            max_repeat_line_ratio=max(0.0, args.subtitle_max_repeat_line_ratio),
                        )
                        if subtitle_text:
                            text = subtitle_text
                            entry_type = f"subtitle_{subtitle_path.suffix.lstrip('.')}"
                            engine = "subtitle"
                            subtitle_used += 1
                            if detector and not language_hint:
                                detected_language = _detect_language_from_text(text)
                                language_hint = detected_language or args.language
                            if args.subtitle_audit:
                                try:
                                    if detector and not language_hint:
                                        detected_language = detector.detect(path)
                                        language_hint = detected_language or args.language
                                    route = router.resolve(language_hint)
                                    audit_engine = route["engine"] or args.engine
                                    audit_model = route["model"] or args.model
                                    audit_language = route["language"] or language_hint
                                    (
                                        audit_text,
                                        audit_engine,
                                        audit_model,
                                        audit_device,
                                        audit_compute_type,
                                    ) = _transcribe_with_fallback(
                                        path,
                                        audit_engine,
                                        audit_model,
                                        audit_language,
                                        path,
                                    )
                                    subtitle_audit_count += 1
                                    audit_record = {
                                        "path": str(path),
                                        "name": path.name,
                                        "subtitle_path": str(subtitle_path),
                                        "subtitle_language": subtitle_lang,
                                        "engine": audit_engine,
                                        "model": audit_model,
                                    }
                                    if audit_device:
                                        audit_record["device"] = audit_device
                                    if audit_compute_type:
                                        audit_record["compute_type"] = audit_compute_type
                                    if audit_text:
                                        ratio, overlap, sub_len, asr_len = _audit_similarity(
                                            subtitle_text,
                                            audit_text,
                                        )
                                        flagged = ratio < args.subtitle_audit_threshold
                                        audit_record.update(
                                            {
                                                "similarity": ratio,
                                                "token_overlap": overlap,
                                                "subtitle_chars": sub_len,
                                                "asr_chars": asr_len,
                                                "flagged": flagged,
                                            }
                                        )
                                        if flagged:
                                            subtitle_audit_flagged += 1
                                    else:
                                        audit_record["error"] = "asr_failed"
                                    if audit_handle:
                                        audit_handle.write(
                                            json.dumps(audit_record, ensure_ascii=False) + "\n"
                                        )
                                except Exception as exc:
                                    print(
                                        f"[Transcribe] Subtitle audit failed for {path}: {exc}",
                                        file=sys.stderr,
                                    )
                        else:
                            reason = "subtitle_missing"
                            if rejected_for_quality:
                                reason = "subtitle_quality_failed"
                                subtitle_quality_failed += 1
                            else:
                                subtitle_missing += 1
                            if missing_handle:
                                missing_handle.write(
                                    json.dumps(
                                        {
                                            "path": str(path),
                                            "name": path.name,
                                            "reason": reason,
                                            "policy": subtitle_policy,
                                            "language_hint": language_hint,
                                        },
                                        ensure_ascii=False,
                                    )
                                    + "\n"
                                )
                            if subtitle_policy == "require":
                                skipped += 1
                                continue
                    if detector and not language_hint:
                        detected_language = detector.detect(path)
                        language_hint = detected_language or args.language
                    route = router.resolve(language_hint)
                    engine = route["engine"] or args.engine
                    model = route["model"] or args.model
                    language_hint = route["language"] or language_hint
                    if engine == "vosk":
                        tmp_audio = extract_audio(path, duration=None)
                        (
                            text,
                            engine,
                            model,
                            runtime_device,
                            runtime_compute_type,
                        ) = _transcribe_with_fallback(
                            tmp_audio,
                            engine,
                            model,
                            language_hint,
                            path,
                        )
                    else:
                        ok, reason = _probe_media_audio(path)
                        if not ok:
                            if denylist_path:
                                if _append_denylist(
                                    path,
                                    denylist_path,
                                    deny_patterns,
                                    deny_seen,
                                    reason or "ffprobe failed",
                                ):
                                    denylist_added += 1
                            skipped += 1
                            denied += 1
                            print(
                                f"[Transcribe] Skipping invalid audio file: {path}",
                                file=sys.stderr,
                            )
                            continue
                        (
                            text,
                            engine,
                            model,
                            runtime_device,
                            runtime_compute_type,
                        ) = _transcribe_with_fallback(
                            path,
                            engine,
                            model,
                            language_hint,
                            path,
                        )
                    if text is None:
                        skipped += 1
                        if denylist_path:
                            if _append_denylist(
                                path,
                                denylist_path,
                                deny_patterns,
                                deny_seen,
                                "garbled transcript",
                            ):
                                denylist_added += 1
                                denied += 1
                        continue
                    entry_type = "audio"
                elif ext in PDF_EXT:
                    ocr_skipped = False
                    native_text = extract_pdf_text(path)
                    native_len = len(native_text or "")
                    text = native_text
                    if native_text:
                        entry_type = "pdf_text"
                    alpha_ratio = _alpha_ratio(native_text)
                    ocr_policy = (args.ocr_policy or "heuristic").strip().lower()
                    should_ocr = False
                    if args.ocr_pdf and ocr_policy != "off":
                        if ocr_policy == "fallback":
                            should_ocr = native_len == 0
                        elif ocr_policy == "force":
                            should_ocr = True
                        else:
                            should_ocr = native_len < 200 or alpha_ratio < 0.2
                    if should_ocr:
                        detected = _detect_lang(native_text)
                        tess_lang = _map_tesseract_lang(detected)
                        ocr_lang = args.ocr_lang
                        if tess_lang and tess_lang not in ocr_lang.split("+"):
                            ocr_lang = f"{tess_lang}+{ocr_lang}"
                        ocr_args = ["--deskew", "--rotate-pages", "--clean-final"]
                        if shutil.which("unpaper") is None:
                            ocr_args = ["--deskew", "--rotate-pages"]
                        if args.ocr_engine == "easyocr":
                            ocr_text = ocr_pdf_easyocr(
                                path, args.ocr_lang, use_gpu=args.device != "cpu"
                            )
                            if ocr_text and (ocr_policy == "force" or len(ocr_text) >= native_len):
                                text = ocr_text
                                entry_type = "ocr_pdf_easyocr"
                                engine = "easyocr"
                        else:
                            ocr_text, ocr_skipped = ocr_pdf_tesseract(
                                path,
                                ocr_lang,
                                force_ocr=(ocr_policy == "force"),
                                extra_args=ocr_args,
                            )
                            if ocr_text and (ocr_policy == "force" or len(ocr_text) >= native_len):
                                text = ocr_text
                                entry_type = "ocr_pdf"
                                engine = "tesseract"
                    if (
                        text is None
                        and ocr_skipped
                        and args.ocr_engine != "easyocr"
                        and ocr_policy in {"heuristic", "force"}
                    ):
                        text, _ = ocr_pdf_tesseract(
                            path,
                            args.ocr_lang,
                            force_ocr=True,
                            extra_args=["--deskew", "--rotate-pages", "--clean-final"],
                        )
                        entry_type = "ocr_pdf_force" if text else entry_type
                    if text is None and native_text:
                        text = native_text
                        entry_type = "pdf_text"
                    text = normalize_pdf_text(text)
                    if args.pdf_images and pdf_images_root:
                        try:
                            images = _extract_pdf_images(path, pdf_images_root)
                        except Exception as exc:
                            print(
                                f"[PDF] Image extraction failed for {path}: {exc}",
                                file=sys.stderr,
                            )
                    if detector and not language_hint:
                        detected_language = _detect_language_from_text(text)
                        language_hint = detected_language or args.language
                elif ext in HTML_EXT:
                    raw = read_text_file(path)
                    if raw is not None:
                        text = extract_html_text(raw)
                        entry_type = "html"
                    if detector and not language_hint:
                        detected_language = _detect_language_from_text(text)
                        language_hint = detected_language or args.language
                elif ext in TEXT_EXT:
                    text = read_text_file(path)
                    entry_type = TEXT_TYPE_OVERRIDES.get(ext, "text")
                    if detector and not language_hint:
                        detected_language = _detect_language_from_text(text)
                        language_hint = detected_language or args.language
            except Exception as exc:
                skipped += 1
                if isinstance(exc, MediaSkipError) and denylist_path:
                    if _append_denylist(
                        path,
                        denylist_path,
                        deny_patterns,
                        deny_seen,
                        str(exc),
                    ):
                        denylist_added += 1
                        denied += 1
                print(f"[Transcribe] Failed for {path}: {exc}", file=sys.stderr)
                continue
            finally:
                if tmp_audio and tmp_audio.exists():
                    tmp_audio.unlink(missing_ok=True)
                if audit_audio and audit_audio.exists():
                    audit_audio.unlink(missing_ok=True)

            base_text = (text or "").strip()
            if not base_text and not images:
                continue
            placeholder_block = _render_pdf_placeholders(images)
            if placeholder_block:
                base_text = f"{base_text}\n\n{placeholder_block}" if base_text else placeholder_block
            if images and not entry_type:
                entry_type = "pdf_images"

            chunks = _split_text(base_text, args.max_chars)
            chunk_total = len(chunks)
            source_id = hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:12]

            record_base = {
                "name": item.get("name", path.name),
                "path": str(path),
                "type": entry_type,
                "language": language_hint,
                "detected_language": detected_language,
                "engine": engine,
                "model": model,
                "source_id": source_id,
            }
            if runtime_device:
                record_base["device"] = runtime_device
            if runtime_compute_type:
                record_base["compute_type"] = runtime_compute_type
            if subtitle_path:
                record_base["subtitle_path"] = str(subtitle_path)
            if subtitle_lang:
                record_base["subtitle_language"] = subtitle_lang
            if subtitle_metrics:
                record_base["subtitle_quality"] = subtitle_metrics
            if subtitle_policy != "off":
                record_base["subtitle_policy"] = subtitle_policy
            if subtitle_audit_similarity is not None:
                record_base["subtitle_audit_similarity"] = subtitle_audit_similarity
                record_base["subtitle_audit_flagged"] = subtitle_audit_flagged_item
            if subtitle_audit_fallback_item:
                record_base["subtitle_audit_fallback"] = True
            if images:
                record_base["images"] = images
                record_base["image_dir"] = str(Path(images[0]["path"]).parent)

            target_handle = output_handle
            if output_mode == "per-file" and per_file_path:
                per_file_path.parent.mkdir(parents=True, exist_ok=True)
                target_handle = per_file_path.open("w", encoding="utf-8")

            try:
                for idx, chunk in enumerate(chunks, start=1):
                    record = dict(record_base)
                    record["text"] = chunk
                    if chunk_total > 1:
                        record["chunk_index"] = idx
                        record["chunk_total"] = chunk_total
                    target_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                    written += 1
            finally:
                if output_mode == "per-file" and per_file_path and target_handle:
                    target_handle.close()
    finally:
        if output_handle:
            output_handle.close()
        if missing_handle:
            missing_handle.close()
        if audit_handle:
            audit_handle.close()

    print(f"Transcriptions written: {written}")
    if subtitle_used:
        print(f"Subtitle transcriptions: {subtitle_used}")
    if subtitle_missing:
        print(f"Subtitle missing: {subtitle_missing}")
    if subtitle_quality_failed:
        print(f"Subtitle quality failed: {subtitle_quality_failed}")
    if subtitle_audit_count:
        print(
            f"Subtitle audits: {subtitle_audit_count} "
            f"(flagged: {subtitle_audit_flagged})"
        )
    if subtitle_audit_fallback_used:
        print(f"Subtitle audit fallback used: {subtitle_audit_fallback_used}")
    if subtitle_audit_fallback_failed:
        print(f"Subtitle audit fallback failed: {subtitle_audit_fallback_failed}")
    print(f"Skipped items: {skipped}")
    if denylist_path:
        print(f"Denylist added: {denylist_added}")
        print(f"Denylist skipped: {denied}")
    if output_mode == "per-file" and output_dir:
        print(f"Output dir: {output_dir.resolve()}")
    else:
        print(f"Output: {output_path.resolve()}")


if __name__ == "__main__":
    main()
