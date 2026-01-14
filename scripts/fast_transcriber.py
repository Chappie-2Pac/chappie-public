#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import chappie_core.fast_transcriber as fast_transcriber


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fast media transcription harness (faster-whisper)")
    parser.add_argument("--allowlist", help="File with media paths to transcribe", required=True)
    parser.add_argument(
        "--output-dir",
        default="storage/transcripts_fast",
        help="Directory for the per-file JSON outputs",
    )
    parser.add_argument(
        "--output-file",
        help="Single JSONL output file (overrides --output-dir)",
    )
    parser.add_argument(
        "--deny-keywords",
        default="",
        help="Comma-separated keywords to skip (case-insensitive)",
    )
    parser.add_argument("--model-id", default="small", help="faster-whisper model id")
    parser.add_argument("--device", default="cuda", help="Device for faster-whisper")
    parser.add_argument("--compute-type", default="float32", help="Compute type for faster-whisper")
    parser.add_argument("--beam-size", type=int, default=5, help="Beam size")
    parser.add_argument("--temperature", type=float, default=0.2, help="Temperature")
    parser.add_argument("--chunk-length", type=float, default=30.0, help="Chunk length in seconds")
    parser.add_argument("--batch-size", type=int, default=3, help="Batch size")
    parser.add_argument("--language", help="Language override (e.g. en)")
    parser.add_argument("--denylist", help="Optional denylist file (patterns/paths)")
    parser.add_argument(
        "--keep-garbled",
        action="store_true",
        help="Keep garbled transcripts instead of skipping them",
    )
    parser.add_argument(
        "--preextract-audio",
        action="store_true",
        help="Pre-extract audio with ffmpeg before transcribing (experimental).",
    )
    parser.add_argument(
        "--preextract-workers",
        type=int,
        default=2,
        help="Concurrent ffmpeg pre-extract workers (default: 2).",
    )
    parser.add_argument(
        "--preextract-hwaccel",
        choices=["auto", "none", "cuda"],
        default="auto",
        help="ffmpeg hwaccel for pre-extract (default: auto).",
    )
    parser.add_argument(
        "--preextract-keep",
        action="store_true",
        help="Keep pre-extracted audio files (default: cleanup).",
    )
    parser.add_argument(
        "--preextract-allow-fallback",
        action="store_true",
        help="Allow fallback to source file if pre-extract/hwaccel fails.",
    )
    parser.add_argument(
        "--preextract-dir",
        help="Directory for pre-extracted audio cache.",
    )
    parser.add_argument(
        "--preextract-ffprobe",
        default="ffprobe",
        help="ffprobe binary for audio checks during pre-extract.",
    )
    return parser.parse_args()


def _load_allowlist(path: Path) -> list[Path]:
    if not path.exists():
        raise FileNotFoundError(f"Allowlist missing: {path}")
    entries = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        file_path = Path(line).expanduser()
        if file_path.exists():
            entries.append(file_path)
    return entries


def _parse_keywords(value: str) -> list[str]:
    return [token.strip().lower() for token in value.split(",") if token.strip()]


def _load_denylist(path: Path | None) -> list[str]:
    if not path or not path.exists():
        return []
    patterns: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line:
            patterns.append(line)
    return patterns


def main() -> None:
    args = parse_args()
    allowlist_path = Path(args.allowlist).expanduser()
    entries = _load_allowlist(allowlist_path)
    if not entries:
        raise SystemExit("No files found in allowlist.")

    output_mode = "per-file" if not args.output_file else "single"
    output_dir = Path(args.output_dir).expanduser() if output_mode == "per-file" else None
    output_file = Path(args.output_file).expanduser() if args.output_file else Path(args.output_dir)

    config = fast_transcriber.FastTranscriberConfig(
        model_id=args.model_id,
        device=args.device,
        compute_type=args.compute_type,
        beam_size=args.beam_size,
        temperature=args.temperature,
        chunk_length=args.chunk_length,
        batch_size=args.batch_size,
        vad_filter=True,
    )
    deny_keywords = _parse_keywords(args.deny_keywords)
    denylist_path = Path(args.denylist).expanduser() if args.denylist else None
    denylist_patterns = _load_denylist(denylist_path)
    preextract_dir = Path(args.preextract_dir).expanduser() if args.preextract_dir else None
    stats = fast_transcriber.transcribe_candidates(
        candidates=entries,
        output_mode=output_mode,
        output_path=output_file,
        output_dir=output_dir,
        config=config,
        language=args.language,
        deny_keywords=deny_keywords,
        denylist_patterns=denylist_patterns,
        denylist_path=denylist_path,
        drop_garbled=not args.keep_garbled,
        preextract_audio=args.preextract_audio,
        preextract_dir=preextract_dir,
        preextract_workers=args.preextract_workers,
        preextract_hwaccel=args.preextract_hwaccel,
        preextract_keep=args.preextract_keep,
        preextract_allow_fallback=args.preextract_allow_fallback,
        preextract_ffprobe_binary=args.preextract_ffprobe,
    )
    print(f"Written {int(stats['records'])} transcripts ({stats['throughput_mib_per_s']:.2f} MiB/s)")


if __name__ == "__main__":
    main()
