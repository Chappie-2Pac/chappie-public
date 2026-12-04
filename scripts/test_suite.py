#!/usr/bin/env python3
"""
Chappie test suite runner (interactive or CLI).
"""

from __future__ import annotations

import argparse
import json
import os
import site
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PYTHON = ROOT / ".venv" / "bin" / "python"
GPU_SMOKE_MEDIA_EXTENSIONS = {
    ".aac",
    ".avi",
    ".flac",
    ".flv",
    ".m4a",
    ".m4v",
    ".mkv",
    ".mov",
    ".mp3",
    ".mp4",
    ".ogg",
    ".opus",
    ".wav",
    ".webm",
    ".wma",
    ".wmv",
}


def _resolve_python(path_hint: str | None) -> str:
    if path_hint:
        return path_hint
    if DEFAULT_PYTHON.exists():
        return str(DEFAULT_PYTHON)
    return sys.executable


def _parse_selection(text: str, available: List[str]) -> List[str]:
    lowered = (text or "").strip().lower()
    if not lowered:
        return []
    if lowered in {"all", "*"}:
        return available
    items = [item.strip() for item in lowered.replace(";", ",").split(",")]
    return [item for item in items if item in available]


def _print_tests(tests: List[dict]) -> None:
    print("Chappie Test Suite")
    for item in tests:
        print(f"{item['id']}) {item['name']}")
        if item.get("description"):
            print(f"   {item['description']}")


def _confirm(prompt: str) -> bool:
    answer = input(prompt).strip().lower()
    return answer in {"y", "yes"}


def _ensure_test_settings(path: Path) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"jetson_prompted": True}
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")


def _test_env() -> dict:
    env = os.environ.copy()
    settings_path = env.get("CHAPPIE_SETTINGS_PATH", "").strip()
    if not settings_path:
        settings_path = str(ROOT / "storage" / "tests" / "settings.json")
        env["CHAPPIE_SETTINGS_PATH"] = settings_path
    _ensure_test_settings(Path(settings_path))
    return env


def _run_commands(commands: List[List[str]]) -> bool:
    ok = True
    for cmd in commands:
        result = subprocess.run(cmd, cwd=ROOT, env=_test_env(), check=False)
        if result.returncode != 0:
            ok = False
            break
    return ok


def _cuda_env_prefix() -> List[str]:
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
        return []
    existing = os.environ.get("LD_LIBRARY_PATH", "")
    parts = [p for p in existing.split(":") if p]
    for path in reversed(candidates):
        if path not in parts:
            parts.insert(0, path)
    return ["env", f"LD_LIBRARY_PATH={':'.join(parts)}"]


def _gpu_smoke_command(python: str, media_path: str, engine: str) -> List[List[str]]:
    target = Path(media_path).expanduser()
    if not target.exists():
        raise FileNotFoundError(target)
    if target.suffix.lower() not in GPU_SMOKE_MEDIA_EXTENSIONS:
        raise ValueError(
            "GPU smoke requires an audio/video file; "
            f"{target.name!r} is not a supported media extension"
        )
    workspace = ROOT / "storage" / "pipelines" / "gpu_smoke_test"
    workspace.mkdir(parents=True, exist_ok=True)
    input_path = workspace / "gpu_smoke_input.jsonl"
    output_path = workspace / "transcribed_text.jsonl"
    payload = {"path": str(target), "name": target.name}
    input_path.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
    prefix = _cuda_env_prefix() if engine == "faster-whisper" else []
    return [
        prefix
        + [
            python,
            "scripts/transcribe_media.py",
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--engine",
            engine,
            "--device",
            "cuda",
            "--model",
            "tiny",
            "--max-chars",
            "200000",
        ]
    ]


def _gpu_pipeline_smoke_command(python: str, media_path: str, engine: str) -> List[List[str]]:
    target = Path(media_path).expanduser()
    if not target.exists():
        raise FileNotFoundError(target)
    if target.suffix.lower() not in GPU_SMOKE_MEDIA_EXTENSIONS:
        raise ValueError(
            "GPU smoke requires an audio/video file; "
            f"{target.name!r} is not a supported media extension"
        )
    run_id = f"gpu_pipeline_smoke_{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d_%H%M%S')}"
    return [
        [
            python,
            "scripts/run_chappie.py",
            "--mode",
            "llm-pipeline",
            "--pipeline-run-id",
            run_id,
            "--pipeline-task",
            "GPU Pipeline Smoke",
            "--pipeline-source",
            str(target),
            "--pipeline-lite",
            "--pipeline-transcribe",
            "--pipeline-stop-after",
            "transcribe",
            "--pipeline-no-auto-batch",
            "--pipeline-no-fast-transcribe",
            "--pipeline-search-provider",
            "none",
            "--pipeline-transcribe-device",
            "cuda",
            "--pipeline-transcribe-engine",
            engine,
            "--pipeline-transcribe-model",
            "tiny",
            "--no-run-settings",
        ]
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Chappie test suite runner")
    parser.add_argument("--list", action="store_true", help="List available tests")
    parser.add_argument("--run", help="Comma-separated test ids or 'all'")
    parser.add_argument("--all", action="store_true", help="Run all tests")
    parser.add_argument("--yes", action="store_true", help="Skip confirmations")
    parser.add_argument("--python", help="Python interpreter to use (default: .venv/bin/python)")
    parser.add_argument(
        "--gpu-smoke-media",
        help="Media file path for GPU transcribe smoke test (or CHAPPIE_GPU_SMOKE_MEDIA).",
    )
    parser.add_argument(
        "--gpu-smoke-engine",
        default="faster-whisper",
        choices=["faster-whisper", "whisper", "vosk"],
        help="Engine for GPU smoke test (default: faster-whisper).",
    )
    args = parser.parse_args()

    python = _resolve_python(args.python)

    gpu_media = args.gpu_smoke_media or os.environ.get("CHAPPIE_GPU_SMOKE_MEDIA", "")
    gpu_engine = args.gpu_smoke_engine

    tests = [
        {
            "id": "1",
            "name": "pytest",
            "description": "Run unit tests (pytest).",
            "commands": [[python, "-m", "pytest"]],
        },
        {
            "id": "2",
            "name": "workflow-validate",
            "description": "Validate workflow YAMLs without execution.",
            "commands": [
                [
                    python,
                    "scripts/run_chappie.py",
                    "--mode",
                    "workflow",
                    "--workflow-validate-only",
                    "--no-run-settings",
                ]
            ],
        },
        {
            "id": "3",
            "name": "pipeline-lite-examples",
            "description": "Lite pipeline with Beispiel.pdf + Beispiel_large.pdf.",
            "commands": [
                [
                    python,
                    "scripts/run_chappie.py",
                    "--mode",
                    "llm-pipeline",
                    "--pipeline-source",
                    "Beispiel.pdf",
                    "--pipeline-source",
                    "Beispiel_large.pdf",
                    "--pipeline-lite",
                    "--pipeline-quality",
                    "--pipeline-evaluate",
                    "--pipeline-train-stub",
                    "--no-run-settings",
                ]
            ],
            "requires": ["Beispiel.pdf", "Beispiel_large.pdf"],
        },
        {
            "id": "4",
            "name": "gpu-transcribe-smoke",
            "description": (
                "Transcribe a single media file on CUDA "
                "(requires --gpu-smoke-media or CHAPPIE_GPU_SMOKE_MEDIA)."
            ),
            "commands": [],
        },
        {
            "id": "5",
            "name": "gpu-pipeline-smoke",
            "description": (
                "Run pipeline transcribe step on CUDA "
                "(requires --gpu-smoke-media or CHAPPIE_GPU_SMOKE_MEDIA)."
            ),
            "commands": [],
        },
    ]

    if args.list:
        _print_tests(tests)
        return 0

    selection = []
    if args.all:
        selection = [item["id"] for item in tests]
    elif args.run:
        selection = _parse_selection(args.run, [item["id"] for item in tests])
    elif sys.stdin.isatty():
        _print_tests(tests)
        choice = input("Select tests (e.g. 1,3 or all): ").strip()
        selection = _parse_selection(choice, [item["id"] for item in tests])

    if not selection:
        print("No tests selected.")
        return 1

    failures = []
    for item in tests:
        if item["id"] not in selection:
            continue
        if item["id"] in {"4", "5"}:
            if not gpu_media:
                print(f"[Skip] {item['name']}: missing --gpu-smoke-media or CHAPPIE_GPU_SMOKE_MEDIA")
                continue
            try:
                if item["id"] == "4":
                    item["commands"] = _gpu_smoke_command(python, gpu_media, gpu_engine)
                else:
                    item["commands"] = _gpu_pipeline_smoke_command(
                        python, gpu_media, gpu_engine
                    )
            except FileNotFoundError:
                print(f"[Skip] {item['name']}: media file not found")
                continue
            except ValueError as exc:
                failures.append(item["name"])
                print(f"[Fail] {item['name']}: {exc}")
                continue
        else:
            required = item.get("requires") or []
            missing = [path for path in required if not (ROOT / path).exists()]
            if missing:
                print(f"[Skip] {item['name']}: missing {', '.join(missing)}")
                continue
        if item["id"] == "3" and sys.stdin.isatty() and not args.yes:
            if not _confirm("Run pipeline example test? [y/N]: "):
                print(f"[Skip] {item['name']}")
                continue
        print(f"[Run] {item['name']}")
        ok = _run_commands(item["commands"])
        if not ok:
            failures.append(item["name"])
            print(f"[Fail] {item['name']}")
        else:
            print(f"[OK] {item['name']}")

    if failures:
        print("Failed:", ", ".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
