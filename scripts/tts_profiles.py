#!/usr/bin/env python3
"""
Manage TTS voice profiles and generate samples.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from interfaces.tts_backends import CommandTTS, EspeakTTS, PiperTTS


DEFAULT_SAMPLE_TEXT = "Hello from Chappie."


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="TTS profile manager")
    subparsers = parser.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser("create", help="Create a new voice profile")
    create.add_argument("--name", required=True, help="Profile name")
    create.add_argument("--engine", choices=["piper", "espeak", "command"], required=True)
    create.add_argument("--model", help="Model path for piper/command engines")
    create.add_argument("--binary", help="Binary path (piper/espeak)")
    create.add_argument("--voice", help="Voice identifier (backend-specific)")
    create.add_argument("--language", help="Language hint (e.g. en, de)")
    create.add_argument("--command-template", help="Command template for command engine")
    create.add_argument("--sample-text", default=DEFAULT_SAMPLE_TEXT, help="Sample text to synthesize")
    create.add_argument("--profile-dir", default="storage/voice_profiles", help="Profile directory")
    create.add_argument("--output", help="Output audio path for the sample")
    create.add_argument(
        "--skip-sample",
        action="store_true",
        help="Create the profile without synthesizing a sample",
    )

    list_cmd = subparsers.add_parser("list", help="List available profiles")
    list_cmd.add_argument("--profile-dir", default="storage/voice_profiles", help="Profile directory")

    show = subparsers.add_parser("show", help="Show a profile JSON")
    show.add_argument("--name", required=True, help="Profile name")
    show.add_argument("--profile-dir", default="storage/voice_profiles", help="Profile directory")

    speak = subparsers.add_parser("speak", help="Synthesize speech using a profile")
    speak.add_argument("--name", required=True, help="Profile name")
    speak.add_argument("--text", required=True, help="Text to synthesize")
    speak.add_argument("--output", required=True, help="Output audio path")
    speak.add_argument("--profile-dir", default="storage/voice_profiles", help="Profile directory")
    return parser.parse_args()


def profile_path(profile_dir: Path, name: str) -> Path:
    return profile_dir / f"{name}.json"


def load_profile(profile_dir: Path, name: str) -> Dict[str, Any]:
    path = profile_path(profile_dir, name)
    if not path.exists():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def build_backend(profile: Dict[str, Any]):
    engine = profile.get("engine")
    if engine == "piper":
        return PiperTTS(
            model_path=profile.get("model_path") or "",
            binary_path=profile.get("binary_path") or "piper",
        )
    if engine == "espeak":
        return EspeakTTS(
            binary_path=profile.get("binary_path") or "espeak-ng",
            voice=profile.get("voice"),
        )
    if engine == "command":
        return CommandTTS(
            command_template=profile.get("command_template") or "",
            model_path=profile.get("model_path"),
        )
    raise ValueError(f"Unsupported engine: {engine}")


def probe_duration(path: Path) -> Optional[float]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=nw=1:nk=1",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return None
    try:
        return float(result.stdout.strip())
    except Exception:
        return None


def cmd_create(args: argparse.Namespace) -> None:
    profile_dir = Path(args.profile_dir).expanduser().resolve()
    profile_dir.mkdir(parents=True, exist_ok=True)
    sample_path = Path(args.output) if args.output else profile_dir / f"{args.name}_sample.wav"

    duration = None
    if not args.skip_sample:
        if args.engine == "piper":
            backend = PiperTTS(model_path=args.model or "", binary_path=args.binary or "piper")
        elif args.engine == "espeak":
            backend = EspeakTTS(binary_path=args.binary or "espeak-ng", voice=args.voice)
        elif args.engine == "command":
            backend = CommandTTS(command_template=args.command_template or "", model_path=args.model)
        else:
            raise ValueError(f"Unsupported engine: {args.engine}")

        backend.synthesize(
            args.sample_text,
            output_path=str(sample_path),
            language=args.language,
            voice=args.voice,
        )

        duration = probe_duration(sample_path)
    profile = {
        "name": args.name,
        "engine": args.engine,
        "model_path": args.model,
        "binary_path": args.binary,
        "voice": args.voice,
        "language": args.language,
        "command_template": args.command_template,
        "sample_text": args.sample_text,
        "sample_output": None if args.skip_sample else str(sample_path),
        "sample_duration": duration,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    path = profile_path(profile_dir, args.name)
    path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Profile saved: {path}")
    if not args.skip_sample:
        print(f"Sample: {sample_path}")


def cmd_list(args: argparse.Namespace) -> None:
    profile_dir = Path(args.profile_dir).expanduser().resolve()
    if not profile_dir.exists():
        print("No profiles directory found.")
        return
    for path in sorted(profile_dir.glob("*.json")):
        print(path.stem)


def cmd_show(args: argparse.Namespace) -> None:
    profile_dir = Path(args.profile_dir).expanduser().resolve()
    profile = load_profile(profile_dir, args.name)
    print(json.dumps(profile, ensure_ascii=False, indent=2))


def cmd_speak(args: argparse.Namespace) -> None:
    profile_dir = Path(args.profile_dir).expanduser().resolve()
    profile = load_profile(profile_dir, args.name)
    backend = build_backend(profile)
    backend.synthesize(
        args.text,
        output_path=args.output,
        language=profile.get("language"),
        voice=profile.get("voice"),
    )
    print(f"Output: {Path(args.output).resolve()}")


def main() -> None:
    args = parse_args()
    if args.command == "create":
        cmd_create(args)
    elif args.command == "list":
        cmd_list(args)
    elif args.command == "show":
        cmd_show(args)
    elif args.command == "speak":
        cmd_speak(args)
    else:
        raise SystemExit(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
