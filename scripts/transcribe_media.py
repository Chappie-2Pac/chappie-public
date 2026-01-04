#!/usr/bin/env python3
"""
Transcribe audio/video files, OCR PDFs, and extract text/HTML into JSONL.
"""

from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import os
import shutil
import site
import subprocess
import sys
import tempfile
import wave
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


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
        "--resume",
        action="store_true",
        help="Skip files already present in output",
    )
    return parser.parse_args()


def _normalize_language(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    return value.strip().lower().split("-")[0].split("_")[0]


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


class Transcriber:
    def __init__(self, engine: str, model_name: str, language: Optional[str], device: str) -> None:
        self.engine = engine
        self.model_name = model_name
        self.language = language
        self.device = device
        self._model = None
        self._impl = None

    def transcribe(self, audio_path: Path) -> str:
        self._ensure_model()
        if self.engine == "vosk":
            return self._transcribe_vosk(audio_path)
        if self.engine == "faster-whisper":
            return self._transcribe_faster_whisper(audio_path)
        if self.engine == "whisper":
            return self._transcribe_whisper(audio_path)
        raise RuntimeError(f"Unsupported transcribe engine: {self.engine}")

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
            compute_type = "int8"
            if device and device != "cpu":
                compute_type = "float16"
            self._model = WhisperModel(self.model_name, device=device or "cpu", compute_type=compute_type)
        elif engine == "whisper":
            import whisper

            device = None if self.device == "auto" else self.device
            if not hasattr(whisper, "load_model"):
                raise RuntimeError("Invalid whisper package detected.")
            self._model = whisper.load_model(self.model_name, device=device)
        else:
            raise RuntimeError(f"Unsupported transcribe engine: {engine}")

    def _transcribe_faster_whisper(self, audio_path: Path) -> str:
        segments, _ = self._model.transcribe(str(audio_path), language=self.language)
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


def extract_audio(path: Path, *, duration: Optional[int]) -> Path:
    ffmpeg = ensure_ffmpeg()
    temp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    temp.close()
    output = Path(temp.name)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(path),
    ]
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
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return output


def ocr_pdf_tesseract(path: Path, lang: str) -> Optional[str]:
    ocrmypdf = shutil.which("ocrmypdf")
    if not ocrmypdf:
        raise RuntimeError("ocrmypdf not found in PATH.")

    with tempfile.TemporaryDirectory() as tmpdir:
        sidecar = Path(tmpdir) / "sidecar.txt"
        out_pdf = Path(tmpdir) / "ocr.pdf"
        cmd = [
            ocrmypdf,
            "--skip-text",
            "--sidecar",
            str(sidecar),
            "--language",
            lang,
            str(path),
            str(out_pdf),
        ]
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            return None
        if not sidecar.exists():
            return None
        text = sidecar.read_text(encoding="utf-8", errors="ignore").strip()
        return text or None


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


def _parse_pdfimages_list(raw: str) -> List[int]:
    pages: List[int] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        lower = line.lower()
        if lower.startswith("page") or set(line) == {"-"}:
            continue
        parts = line.split()
        if not parts:
            continue
        try:
            page = int(parts[0])
        except ValueError:
            continue
        pages.append(page)
    return pages


def _safe_pdf_image_dir(root: Path, source: Path) -> Path:
    stem = source.stem or "pdf"
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_"}) else "_" for ch in stem).strip("_")
    if not safe:
        safe = "pdf"
    digest = hashlib.sha1(str(source).encode("utf-8")).hexdigest()[:8]
    return root / f"{safe}_{digest}"


def _extract_pdf_images(path: Path, output_root: Path) -> List[Dict[str, Any]]:
    pdfimages = shutil.which("pdfimages")
    if not pdfimages:
        raise RuntimeError("pdfimages not found in PATH.")
    output_root.mkdir(parents=True, exist_ok=True)
    image_dir = _safe_pdf_image_dir(output_root, path)
    image_dir.mkdir(parents=True, exist_ok=True)
    prefix = image_dir / "img"
    pages: List[int] = []
    try:
        result = subprocess.run(
            [pdfimages, "-list", str(path)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.stdout:
            pages = _parse_pdfimages_list(result.stdout)
    except Exception:
        pages = []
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
    results: List[Dict[str, Any]] = []
    for idx, image_path in enumerate(images, start=1):
        page = pages[idx - 1] if idx - 1 < len(pages) else None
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
    if output_mode == "per-file":
        if args.output_dir:
            output_dir = Path(args.output_dir).expanduser()
        else:
            output_dir = output_path.parent / "transcribed_text"
        output_dir.mkdir(parents=True, exist_ok=True)

    processed_paths = set()
    if output_mode == "single" and args.resume and output_path.exists():
        for item in load_jsonl(output_path):
            path = item.get("path")
            if path:
                processed_paths.add(path)

    language_map = _load_language_map(args.language_map)
    router = LanguageRouter(language_map, default_engine=args.engine, default_model=args.model)
    detector = None
    if args.auto_language:
        detector = LanguageDetector(
            model_name=args.language_detect_model,
            device=args.device,
            sample_seconds=args.language_detect_seconds,
        )

    transcribers: Dict[Tuple[str, str, Optional[str], str], Transcriber] = {}
    pdf_images_root: Optional[Path] = None
    if args.pdf_images:
        if args.pdf_images_dir:
            pdf_images_root = Path(args.pdf_images_dir).expanduser()
        else:
            pdf_images_root = output_path.parent / "pdf_images"

    def get_transcriber(engine: str, model: str, language: Optional[str]) -> Transcriber:
        key = (engine, model, language, args.device)
        if key not in transcribers:
            transcribers[key] = Transcriber(
                engine=engine,
                model_name=model,
                language=language,
                device=args.device,
            )
        return transcribers[key]

    written = 0
    skipped = 0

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

            per_file_path: Optional[Path] = None
            if output_mode == "per-file" and output_dir:
                per_file_path = output_dir / _safe_output_name(path)
                if args.resume and per_file_path.exists():
                    continue

            ext = path.suffix.lower()
            text: Optional[str] = None
            entry_type: Optional[str] = None
            tmp_audio: Optional[Path] = None
            detected_language: Optional[str] = None
            images: List[Dict[str, Any]] = []
            language_hint = item.get("language") or args.language
            engine: Optional[str] = None
            model: Optional[str] = None

            try:
                if ext in VIDEO_EXT:
                    if detector and not language_hint:
                        detected_language = detector.detect(path)
                        language_hint = detected_language or args.language
                    route = router.resolve(language_hint)
                    engine = route["engine"] or args.engine
                    model = route["model"] or args.model
                    language_hint = route["language"] or language_hint
                    tmp_audio = extract_audio(path, duration=None)
                    text = get_transcriber(engine, model, language_hint).transcribe(tmp_audio)
                    entry_type = "video"
                elif ext in AUDIO_EXT:
                    if detector and not language_hint:
                        detected_language = detector.detect(path)
                        language_hint = detected_language or args.language
                    route = router.resolve(language_hint)
                    engine = route["engine"] or args.engine
                    model = route["model"] or args.model
                    language_hint = route["language"] or language_hint
                    if engine == "vosk":
                        tmp_audio = extract_audio(path, duration=None)
                        text = get_transcriber(engine, model, language_hint).transcribe(tmp_audio)
                    else:
                        text = get_transcriber(engine, model, language_hint).transcribe(path)
                    entry_type = "audio"
                elif ext in PDF_EXT:
                    if args.ocr_pdf:
                        if args.ocr_engine == "easyocr":
                            text = ocr_pdf_easyocr(
                                path, args.ocr_lang, use_gpu=args.device != "cpu"
                            )
                            entry_type = "ocr_pdf_easyocr"
                        else:
                            text = ocr_pdf_tesseract(path, args.ocr_lang)
                            entry_type = "ocr_pdf"
                    if text is None:
                        text = extract_pdf_text(path)
                        entry_type = "pdf_text" if text else entry_type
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
                print(f"[Transcribe] Failed for {path}: {exc}", file=sys.stderr)
                continue
            finally:
                if tmp_audio and tmp_audio.exists():
                    tmp_audio.unlink(missing_ok=True)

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
            if images:
                record_base["images"] = images
                record_base["image_dir"] = str(Path(images[0]["path"]).parent)

            target_handle = output_handle
            if output_mode == "per-file" and per_file_path:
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

    print(f"Transcriptions written: {written}")
    print(f"Skipped items: {skipped}")
    if output_mode == "per-file" and output_dir:
        print(f"Output dir: {output_dir.resolve()}")
    else:
        print(f"Output: {output_path.resolve()}")


if __name__ == "__main__":
    main()
