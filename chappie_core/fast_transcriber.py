from __future__ import annotations

import fnmatch
import math
import os
import inspect
import json
import sys
import time
import ctypes
import site
import subprocess
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from collections import Counter
from typing import Callable, Iterable, Dict, List, Optional, Sequence, Tuple

from chappie_core.transcribe_utils import (
    faster_whisper_supports_batch_size,
    looks_like_garbage_transcript,
)

try:
    from faster_whisper import WhisperModel
except Exception as exc:  # pragma: no cover - exercised on lightweight installs
    # Importing the pipeline should remain possible when a user only needs
    # text curation or the CLI. The dependency is required at the point where
    # media transcription is actually requested, not for module discovery.
    WhisperModel = None  # type: ignore[assignment,misc]
    _FASTER_WHISPER_IMPORT_ERROR: Optional[BaseException] = exc
else:
    _FASTER_WHISPER_IMPORT_ERROR = None


@dataclass
class FastTranscriberConfig:
    model_id: str
    device: str
    compute_type: str
    beam_size: int
    temperature: float
    batch_size: int
    vad_filter: bool
    chunk_length: float


LOW_AVG_LOGPROB = -1.0
HIGH_COMPRESSION_RATIO = 2.4
HIGH_NO_SPEECH_PROBABILITY = 0.8


class FastTranscriber:
    def __init__(self, config: FastTranscriberConfig) -> None:
        if WhisperModel is None:
            raise RuntimeError(
                "faster-whisper is required for fast transcription. "
                "Install the optional runtime dependencies with "
                "`pip install .[runtime]` or `pip install faster-whisper`."
            ) from _FASTER_WHISPER_IMPORT_ERROR
        if (config.device or "").lower() in {"cuda", "auto"}:
            _preload_cuda_libs()
        self._config = config
        self._model = WhisperModel(
            config.model_id,
            device=config.device,
            compute_type=config.compute_type,
        )
        self._supports_batch_size = faster_whisper_supports_batch_size()
        self._allowed_transcribe_args: Optional[set[str]] = None
        self._supports_kwargs = False
        try:
            signature = inspect.signature(self._model.transcribe)
            params = signature.parameters
            self._supports_kwargs = any(
                param.kind == inspect.Parameter.VAR_KEYWORD for param in params.values()
            )
            if not self._supports_kwargs:
                self._allowed_transcribe_args = set(params.keys())
            if "batch_size" not in params and not self._supports_kwargs:
                self._supports_batch_size = False
        except (TypeError, ValueError):
            pass

    def transcribe(
        self,
        media_path: Path,
        *,
        language: Optional[str] = None,
    ) -> Tuple[str, List[Dict[str, object]], Optional[str]]:
        kwargs = {
            "beam_size": self._config.beam_size,
            "temperature": self._config.temperature,
            "batch_size": self._config.batch_size,
            "vad_filter": self._config.vad_filter,
            "chunk_length": max(1, int(round(self._config.chunk_length))),
        }
        if language:
            kwargs["language"] = language
        if not self._supports_batch_size:
            kwargs.pop("batch_size", None)
        if self._allowed_transcribe_args is not None:
            kwargs = {key: value for key, value in kwargs.items() if key in self._allowed_transcribe_args}
        raw_segments, info = self._model.transcribe(str(media_path), **kwargs)
        segments_list = list(raw_segments)
        final_text = " ".join(segment.text for segment in segments_list).strip()
        detected_language = getattr(info, "language", None) if info else None
        segments_dicts = [asdict(segment) for segment in segments_list]
        return final_text, segments_dicts, detected_language


def _filter_kwargs(func: Callable[..., object], kwargs: Dict[str, object]) -> Dict[str, object]:
    try:
        signature = inspect.signature(func)
        params = signature.parameters
        if any(param.kind == inspect.Parameter.VAR_KEYWORD for param in params.values()):
            return kwargs
        return {key: value for key, value in kwargs.items() if key in params}
    except (ValueError, TypeError):
        return kwargs


def _preload_cuda_libs() -> None:
    if os.environ.get("CHAPPIE_SKIP_CUDA_LIBS") == "1":
        return
    paths = []
    for base in site.getsitepackages() + [site.getusersitepackages()]:
        if not base:
            continue
        root = Path(base)
        cudnn_root = root / "nvidia" / "cudnn" / "lib"
        if cudnn_root.exists():
            paths.append(cudnn_root)
    if not paths:
        return
    existing = os.environ.get("LD_LIBRARY_PATH", "")
    parts = [p for p in existing.split(":") if p]
    updated = False
    for path in reversed([str(p) for p in paths]):
        if path not in parts:
            parts.insert(0, path)
            updated = True
    if updated:
        os.environ["LD_LIBRARY_PATH"] = ":".join(parts)
    for cudnn_root in paths:
        for candidate in cudnn_root.glob("libcudnn*.so.9"):
            try:
                ctypes.CDLL(str(candidate))
            except OSError:
                continue


def _ensure_ffmpeg_available(binary: str) -> None:
    try:
        subprocess.run([binary, "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    except FileNotFoundError as exc:
        raise RuntimeError(f"ffmpeg binary not found: {binary}") from exc
    except subprocess.CalledProcessError:
        return


def _ensure_ffprobe_available(binary: str) -> bool:
    try:
        subprocess.run([binary, "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    except FileNotFoundError:
        return False
    except subprocess.CalledProcessError:
        return True
    return True


def _probe_audio_stream(path: Path, *, ffprobe_binary: str) -> Tuple[Optional[bool], Optional[str]]:
    cmd = [
        ffprobe_binary,
        "-v",
        "error",
        "-select_streams",
        "a",
        "-show_entries",
        "stream=index",
        "-of",
        "csv=p=0",
        str(path),
    ]
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except FileNotFoundError:
        return None, "ffprobe_not_found"
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if result.returncode != 0:
        error = result.stderr.strip() or "ffprobe_failed"
        return None, error
    return bool(result.stdout.strip()), None


def _is_verbose_logging() -> bool:
    level = os.environ.get("CHAPPIE_LOG_LEVEL", "INFO").upper()
    return level in {"DEBUG", "TRACE"}


_HWACCEL_CACHE: Dict[Tuple[str, str], bool] = {}


def _ffmpeg_supports_hwaccel(binary: str, accel: str) -> bool:
    key = (binary, accel)
    if key in _HWACCEL_CACHE:
        return _HWACCEL_CACHE[key]
    try:
        result = subprocess.run(
            [binary, "-hide_banner", "-hwaccels"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=True,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        _HWACCEL_CACHE[key] = False
        return False
    candidates = [line.strip().lower() for line in result.stdout.splitlines() if line.strip()]
    supported = accel.strip().lower() in candidates
    _HWACCEL_CACHE[key] = supported
    return supported


def _resolve_hwaccel(
    requested: str,
    *,
    ffmpeg_binary: str,
    allow_fallback: bool,
) -> Tuple[Optional[str], bool]:
    value = (requested or "").strip().lower()
    if value in {"", "auto"}:
        if _ffmpeg_supports_hwaccel(ffmpeg_binary, "cuda"):
            return "cuda", True
        return None, False
    if value in {"none", "off", "false", "0"}:
        return None, False
    if _ffmpeg_supports_hwaccel(ffmpeg_binary, value):
        return value, True
    if allow_fallback:
        return None, False
    raise RuntimeError(f"ffmpeg hwaccel '{value}' is not available")


def _build_ffmpeg_command(
    source: Path,
    target: Path,
    *,
    ffmpeg_binary: str,
    hwaccel: Optional[str],
    sample_rate: int,
    channels: int,
) -> List[str]:
    cmd = [
        ffmpeg_binary,
        "-y",
        "-hide_banner",
        "-nostdin",
    ]
    if hwaccel:
        cmd.extend(["-hwaccel", hwaccel])
    cmd.extend(
        [
            "-i",
            str(source),
            "-vn",
            "-ac",
            str(channels),
            "-ar",
            str(sample_rate),
            "-f",
            "wav",
            str(target),
        ]
    )
    return cmd


def _preextract_audio(
    source: Path,
    *,
    target_dir: Path,
    ffmpeg_binary: str,
    hwaccel: Optional[str],
    sample_rate: int,
    channels: int,
    allow_fallback: bool,
) -> Tuple[Path, float, bool]:
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{_sanitize_filename(source.stem)}_{uuid.uuid4().hex}.wav"
    start = time.time()
    cmd = _build_ffmpeg_command(
        source,
        target,
        ffmpeg_binary=ffmpeg_binary,
        hwaccel=hwaccel,
        sample_rate=sample_rate,
        channels=channels,
    )
    fallback_used = False
    result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0 and hwaccel and allow_fallback:
        fallback_used = True
        cmd = _build_ffmpeg_command(
            source,
            target,
            ffmpeg_binary=ffmpeg_binary,
            hwaccel=None,
            sample_rate=sample_rate,
            channels=channels,
        )
        result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        error = result.stderr.strip() or "unknown ffmpeg error"
        raise RuntimeError(f"ffmpeg pre-extract failed for {source.name}: {error}")
    return target, time.time() - start, fallback_used


def _resolve_preextract_dir(
    *,
    preextract_dir: Optional[Path],
    output_dir: Optional[Path],
    output_path: Path,
) -> Path:
    if preextract_dir:
        return preextract_dir
    base = output_dir or output_path.parent
    return base / "audio_cache"


def _iter_preextracted_inputs(
    candidates: Iterable[Path],
    *,
    ffmpeg_binary: str,
    preextract_dir: Path,
    preextract_workers: int,
    hwaccel: Optional[str],
    sample_rate: int,
    channels: int,
    allow_fallback: bool,
) -> Iterable[Tuple[Path, Optional[Path], float, bool, Optional[Exception]]]:
    worker_count = max(1, int(preextract_workers))
    iterator = iter(candidates)
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        futures: Dict[object, Path] = {}

        def submit(path: Path) -> None:
            future = executor.submit(
                _preextract_audio,
                path,
                target_dir=preextract_dir,
                ffmpeg_binary=ffmpeg_binary,
                hwaccel=hwaccel,
                sample_rate=sample_rate,
                channels=channels,
                allow_fallback=allow_fallback,
            )
            futures[future] = path

        for _ in range(worker_count):
            try:
                submit(next(iterator))
            except StopIteration:
                break

        while futures:
            done, _ = wait(futures.keys(), return_when=FIRST_COMPLETED)
            for future in done:
                path = futures.pop(future)
                try:
                    target, duration, fallback_used = future.result()
                    yield path, target, duration, fallback_used, None
                except Exception as exc:
                    yield path, None, 0.0, False, exc
                try:
                    submit(next(iterator))
                except StopIteration:
                    continue


def _serialize_record(
    path: Path,
    *,
    text: str,
    segments: List[Dict[str, object]],
    config: FastTranscriberConfig,
    language: Optional[str],
    detected_language: Optional[str],
) -> Dict[str, object]:
    resolved_detected_language = detected_language or language or "und"
    duration = segments[-1].get("end", 0.0) if segments else 0.0
    return {
        "name": path.name,
        "path": str(path),
        "type": "video",
        "language": language or resolved_detected_language,
        "detected_language": resolved_detected_language,
        "engine": "faster-whisper",
        "model": config.model_id,
        "size": path.stat().st_size,
        "segments": segments,
        "duration_seconds": duration,
        "text": text,
        "transcript_quality": _transcript_quality(segments),
    }


def _numeric_segment_values(segments: Sequence[Dict[str, object]], key: str) -> List[float]:
    values: List[float] = []
    for segment in segments:
        value = segment.get(key)
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            values.append(float(value))
    return values


def _transcript_quality(segments: Sequence[Dict[str, object]]) -> Dict[str, object]:
    """Return observable decoder signals without pretending they prove semantics."""

    logprobs = _numeric_segment_values(segments, "avg_logprob")
    compression = _numeric_segment_values(segments, "compression_ratio")
    no_speech = _numeric_segment_values(segments, "no_speech_prob")
    flags: List[str] = []
    if logprobs and sum(logprobs) / len(logprobs) < LOW_AVG_LOGPROB:
        flags.append("low_avg_logprob")
    if compression and max(compression) > HIGH_COMPRESSION_RATIO:
        flags.append("high_compression_ratio")
    if no_speech and max(no_speech) > HIGH_NO_SPEECH_PROBABILITY:
        flags.append("high_no_speech_probability")
    if not (logprobs or compression or no_speech):
        status = "unknown"
    else:
        status = "review" if flags else "ok"
    quality: Dict[str, object] = {"status": status, "flags": flags}
    if logprobs:
        quality["avg_logprob"] = round(sum(logprobs) / len(logprobs), 6)
        quality["min_avg_logprob"] = round(min(logprobs), 6)
    if compression:
        quality["max_compression_ratio"] = round(max(compression), 6)
    if no_speech:
        quality["max_no_speech_probability"] = round(max(no_speech), 6)
    return quality


def _sanitize_filename(value: str) -> str:
    safe = []
    for char in value:
        if char.isalnum() or char in {"-", "_"}:
            safe.append(char)
        else:
            safe.append("_")
    cleaned = "".join(safe).strip("_")
    return cleaned or "record"


def _safe_path_part(value: str) -> str:
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_", "."}) else "_" for ch in value).strip("_")
    return safe or "part"


def _build_output_path(
    *,
    output_dir: Path,
    source_path: Path,
    common_root: Optional[Path],
) -> Path:
    rel: Optional[Path] = None
    if common_root:
        try:
            rel = source_path.resolve().relative_to(common_root)
        except Exception:
            rel = None
    if rel:
        parent_parts = [_safe_path_part(part) for part in rel.parent.parts if part not in {"", os.sep}]
        stem = _safe_path_part(rel.stem or source_path.stem or source_path.name)
        target_dir = output_dir.joinpath(*parent_parts) if parent_parts else output_dir
        return target_dir / f"{stem}.jsonl"
    return output_dir / f"{_sanitize_filename(source_path.stem)}.jsonl"


def _should_deny(path: Path, deny_keywords: Sequence[str]) -> bool:
    if not deny_keywords:
        return False
    lower = str(path).lower()
    return any(keyword in lower for keyword in deny_keywords)


def _matches_denylist(path: Path, patterns: Sequence[str]) -> bool:
    if not patterns:
        return False
    name = path.name
    full = str(path)
    lower_name = name.lower()
    lower_full = full.lower()
    for pattern in patterns:
        pattern = pattern.strip()
        if not pattern:
            continue
        if pattern == name or pattern == full:
            return True
        lower_pattern = pattern.lower()
        if fnmatch.fnmatch(name, pattern) or fnmatch.fnmatch(full, pattern):
            return True
        if fnmatch.fnmatch(lower_name, lower_pattern) or fnmatch.fnmatch(lower_full, lower_pattern):
            return True
    return False


def _append_denylist(path: Path, denylist_path: Optional[Path], reason: str) -> None:
    if not denylist_path:
        return
    denylist_path.parent.mkdir(parents=True, exist_ok=True)
    with denylist_path.open("a", encoding="utf-8") as handle:
        handle.write(str(path) + "\n")
    print(f"[fast_transcribe] Added to denylist: {path} ({reason})", file=sys.stderr)


def _record_preextract_error(
    reasons: Dict[str, int],
    samples: List[Dict[str, str]],
    *,
    path: Path,
    reason: str,
    detail: Optional[str] = None,
    max_samples: int = 20,
) -> None:
    reasons[reason] = reasons.get(reason, 0) + 1
    if len(samples) >= max_samples:
        return
    entry = {"path": str(path), "reason": reason}
    if detail:
        entry["detail"] = detail
    samples.append(entry)


def transcribe_candidates(
    *,
    candidates: Iterable[Path],
    output_mode: str,
    output_path: Path,
    output_dir: Optional[Path],
    config: FastTranscriberConfig,
    language: Optional[str],
    deny_keywords: Sequence[str],
    denylist_patterns: Sequence[str] = (),
    denylist_path: Optional[Path] = None,
    drop_garbled: bool = True,
    preextract_audio: bool = False,
    preextract_dir: Optional[Path] = None,
    preextract_workers: int = 2,
    preextract_hwaccel: str = "auto",
    preextract_keep: bool = False,
    preextract_allow_fallback: bool = False,
    preextract_ffmpeg_binary: str = "ffmpeg",
    preextract_ffprobe_binary: str = "ffprobe",
    preextract_sample_rate: int = 16000,
    preextract_channels: int = 1,
    skip_existing: bool = False,
) -> Dict[str, object]:
    transcriber = FastTranscriber(config)
    fallback_transcriber: Optional[FastTranscriber] = None
    float32_retries = 0
    float32_success = 0
    float32_failures = 0
    garbled_skipped = 0
    error_count = 0
    error_samples: List[Dict[str, str]] = []
    max_error_samples = 20
    existing_skipped = 0
    compute_type_lower = (config.compute_type or "").strip().lower()
    total_bytes = 0
    total_seconds = 0.0
    records = 0
    preextract_enabled = bool(preextract_audio)
    preextract_seconds = 0.0
    preextract_success = 0
    preextract_failures = 0
    preextract_hwaccel_fallbacks = 0
    preextract_source_fallbacks = 0
    preextract_audio_checked = 0
    preextract_audio_skipped = 0
    preextract_audio_errors = 0
    preextract_error_reasons: Dict[str, int] = {}
    preextract_error_samples: List[Dict[str, str]] = []
    resolved_hwaccel: Optional[str] = None
    hwaccel_available = False
    ffprobe_available = False
    preextract_cache_dir: Optional[Path] = None
    transcript_quality_flag_counts: Counter[str] = Counter()
    transcript_quality_flagged = 0
    candidate_list = list(candidates)
    common_root: Optional[Path] = None
    if candidate_list:
        try:
            common_root = Path(os.path.commonpath([str(path.resolve()) for path in candidate_list]))
        except Exception:
            common_root = None
    if output_mode == "per-file" and output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
        if skip_existing:
            filtered: List[Path] = []
            for path in candidate_list:
                target = _build_output_path(
                    output_dir=output_dir,
                    source_path=path,
                    common_root=common_root,
                )
                try:
                    if target.exists() and target.stat().st_size > 0:
                        existing_skipped += 1
                        continue
                except OSError:
                    pass
                filtered.append(path)
            candidate_list = filtered

    single_handle = None
    if output_mode == "single":
        single_handle = output_path.open("w", encoding="utf-8")

    try:
        if preextract_enabled:
            _ensure_ffmpeg_available(preextract_ffmpeg_binary)
            ffprobe_available = _ensure_ffprobe_available(preextract_ffprobe_binary)
            if ffprobe_available:
                filtered_candidates: List[Path] = []
                for path in candidate_list:
                    if not path.exists():
                        continue
                    has_audio, error = _probe_audio_stream(path, ffprobe_binary=preextract_ffprobe_binary)
                    preextract_audio_checked += 1
                    if error:
                        preextract_audio_errors += 1
                        _record_preextract_error(
                            preextract_error_reasons,
                            preextract_error_samples,
                            path=path,
                            reason="ffprobe_failed",
                            detail=error,
                        )
                        filtered_candidates.append(path)
                        continue
                    if not has_audio:
                        preextract_audio_skipped += 1
                        _record_preextract_error(
                            preextract_error_reasons,
                            preextract_error_samples,
                            path=path,
                            reason="no_audio_stream",
                        )
                        _append_denylist(path, denylist_path, "no audio stream")
                        continue
                    filtered_candidates.append(path)
                candidate_list = filtered_candidates
            resolved_hwaccel, hwaccel_available = _resolve_hwaccel(
                preextract_hwaccel,
                ffmpeg_binary=preextract_ffmpeg_binary,
                allow_fallback=preextract_allow_fallback,
            )
            preextract_cache_dir = _resolve_preextract_dir(
                preextract_dir=preextract_dir,
                output_dir=output_dir,
                output_path=output_path,
            )
            input_stream = _iter_preextracted_inputs(
                candidate_list,
                ffmpeg_binary=preextract_ffmpeg_binary,
                preextract_dir=preextract_cache_dir,
                preextract_workers=preextract_workers,
                hwaccel=resolved_hwaccel,
                sample_rate=preextract_sample_rate,
                channels=preextract_channels,
                allow_fallback=preextract_allow_fallback,
            )
        else:
            input_stream = ((path, path, 0.0, False, None) for path in candidate_list)

        for path, media_input, preextract_duration, hwaccel_fallback, preextract_error in input_stream:
            if _should_deny(path, deny_keywords):
                continue
            if _matches_denylist(path, denylist_patterns):
                continue
            if not path.exists():
                continue
            if preextract_enabled:
                if preextract_error:
                    preextract_failures += 1
                    _record_preextract_error(
                        preextract_error_reasons,
                        preextract_error_samples,
                        path=path,
                        reason="preextract_failed",
                        detail=f"{type(preextract_error).__name__}: {preextract_error}",
                    )
                    if preextract_allow_fallback:
                        preextract_source_fallbacks += 1
                        media_input = path
                        if _is_verbose_logging():
                            reason = str(preextract_error).strip()
                            suffix = f" ({reason})" if reason else ""
                            print(
                                f"[fast_transcribe] Pre-extract failed for {path.name}; using source file.{suffix}",
                                file=sys.stderr,
                            )
                    else:
                        _append_denylist(path, denylist_path, "pre-extract failed")
                        continue
                else:
                    preextract_success += 1
                    preextract_seconds += preextract_duration
                    if hwaccel_fallback:
                        preextract_hwaccel_fallbacks += 1
                if not media_input:
                    _append_denylist(path, denylist_path, "pre-extract failed")
                    continue
            try:
                start = time.time()
                text, segments, detected_language = transcriber.transcribe(
                    media_input, language=language
                )
                duration = time.time() - start
                fallback_extra = 0.0
                garbled = looks_like_garbage_transcript(text)
                try:
                    total_bytes += path.stat().st_size
                except OSError:
                    pass
                if compute_type_lower != "float32" and garbled:
                    float32_retries += 1
                    if fallback_transcriber is None:
                        fallback_config = replace(config, compute_type="float32")
                        fallback_transcriber = FastTranscriber(fallback_config)
                    attempt_failed = False
                    fallback_start = time.time()
                    try:
                        alt_text, alt_segments, alt_language = fallback_transcriber.transcribe(
                            path, language=language
                        )
                    except Exception as exc:  # pragma: no cover
                        attempt_failed = True
                        print(
                            f"[fast_transcribe] Float32 retry failed for {path.name}: {exc}",
                            file=sys.stderr,
                        )
                    else:
                        if not looks_like_garbage_transcript(alt_text):
                            float32_success += 1
                            text, segments, detected_language = alt_text, alt_segments, alt_language
                            print(
                                f"[fast_transcribe] Suspect output for {path.name}; retried with float32.",
                                file=sys.stderr,
                            )
                            garbled = False
                        else:
                            attempt_failed = True
                            print(
                                f"[fast_transcribe] Float32 retry for {path.name} still looks garbled.",
                            file=sys.stderr,
                        )
                    if attempt_failed:
                        float32_failures += 1
                    fallback_extra = time.time() - fallback_start
                if garbled and drop_garbled:
                    garbled_skipped += 1
                    _append_denylist(path, denylist_path, "garbled transcript")
                    continue
                transcript_quality = _transcript_quality(segments)
                quality_flags = transcript_quality.get("flags")
                if isinstance(quality_flags, list) and quality_flags:
                    transcript_quality_flagged += 1
                    transcript_quality_flag_counts.update(str(flag) for flag in quality_flags)
                total_seconds += duration + fallback_extra
                record = _serialize_record(
                    path,
                    text=text,
                    segments=segments,
                    config=config,
                    language=language,
                    detected_language=detected_language,
                )
                if output_mode == "per-file" and output_dir:
                    target = _build_output_path(
                        output_dir=output_dir,
                        source_path=path,
                        common_root=common_root,
                    )
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("w", encoding="utf-8") as handle:
                        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                elif single_handle:
                    single_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                records += 1
            except Exception as exc:
                error_count += 1
                if len(error_samples) < max_error_samples:
                    error_samples.append(
                        {
                            "path": str(path),
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
                _append_denylist(path, denylist_path, f"transcribe error: {exc}")
            finally:
                if preextract_enabled and media_input != path and not preextract_keep:
                    try:
                        media_input.unlink()
                    except OSError:
                        pass
    finally:
        if single_handle:
            single_handle.close()

    throughput = (total_bytes / 1024**2) / total_seconds if total_seconds > 0 else 0.0
    stats = {
        "records": records,
        "duration_seconds": total_seconds,
        "bytes": total_bytes,
        "throughput_mib_per_s": throughput,
    }
    if float32_retries:
        stats["float32_retries"] = float32_retries
        stats["float32_success"] = float32_success
        stats["float32_failures"] = float32_failures
    if garbled_skipped:
        stats["garbled_skipped"] = garbled_skipped
    if error_count:
        stats["errors"] = error_count
    if error_samples:
        stats["error_samples"] = error_samples
    if existing_skipped:
        stats["existing_skipped"] = existing_skipped
    if preextract_enabled:
        stats["preextract"] = {
            "enabled": True,
            "workers": int(preextract_workers),
            "hwaccel_requested": preextract_hwaccel,
            "hwaccel_resolved": resolved_hwaccel or "none",
            "hwaccel_available": bool(hwaccel_available),
            "ffprobe_available": bool(ffprobe_available),
            "success": preextract_success,
            "failures": preextract_failures,
            "hwaccel_fallbacks": preextract_hwaccel_fallbacks,
            "source_fallbacks": preextract_source_fallbacks,
            "duration_seconds": round(preextract_seconds, 2),
        }
        if ffprobe_available:
            stats["preextract"]["audio_checked"] = preextract_audio_checked
            stats["preextract"]["audio_skipped"] = preextract_audio_skipped
            if preextract_audio_errors:
                stats["preextract"]["audio_errors"] = preextract_audio_errors
        else:
            stats["preextract"]["audio_check"] = "ffprobe_missing"
        if preextract_error_reasons:
            stats["preextract"]["error_reasons"] = preextract_error_reasons
        if preextract_error_samples:
            stats["preextract"]["error_samples"] = preextract_error_samples
        if preextract_keep:
            stats["preextract"]["keep"] = True
        if preextract_cache_dir:
            stats["preextract"]["dir"] = str(preextract_cache_dir)
    if transcript_quality_flagged:
        stats["transcript_quality"] = {
            "flagged_records": transcript_quality_flagged,
            "flag_counts": dict(sorted(transcript_quality_flag_counts.items())),
            "policy": "flag for review; decoder signals do not prove semantic correctness",
        }
    return stats
