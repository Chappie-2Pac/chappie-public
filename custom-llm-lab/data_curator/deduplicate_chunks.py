#!/usr/bin/env python3
"""
deduplicate_chunks.py
- Exact + Near deduplication
- Input:  train_chunks.jsonl (or directory)
- Output: train_chunks_dedup.jsonl (or directory)
"""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Dict, Iterable, Optional, TextIO

try:
    import orjson
except Exception:
    orjson = None


def _json_loads(raw: str) -> dict:
    if orjson:
        return orjson.loads(raw)
    return json.loads(raw)


def _json_dumps(payload: dict) -> str:
    if orjson:
        return orjson.dumps(payload).decode("utf-8")
    return json.dumps(payload, ensure_ascii=False)

# =========================
# CONFIG
# =========================

INPUT_FILE = Path("train_chunks.jsonl")
OUTPUT_FILE = Path("train_chunks_dedup.jsonl")

MIN_CHARS = 200
SHINGLE_SIZE = 5
JACCARD_THRESHOLD = 0.9

# =========================
# HELPERS
# =========================

def load_jsonl(path: Path):
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield _json_loads(line)

def normalize(text: str) -> str:
    return " ".join(text.lower().split())

def sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()

def shingles(text: str):
    words = text.split()
    for i in range(len(words) - SHINGLE_SIZE + 1):
        yield " ".join(words[i:i + SHINGLE_SIZE])

def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _safe_output_name(value: str) -> str:
    raw = value or "source"
    stem = Path(raw).stem or raw
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_"}) else "_" for ch in stem).strip("_")
    if not safe:
        safe = "source"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{safe}_{digest}.jsonl"


def _extract_source(item: dict, fallback: str) -> str:
    for key in ("source_path", "path", "source_name", "name", "source_id"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return fallback


def _iter_inputs(input_path: Path) -> Iterable[Path]:
    if input_path.is_dir():
        return sorted(input_path.glob("*.jsonl"))
    return [input_path]

def _resolve_rust_dedup_bin(explicit: str) -> Optional[Path]:
    if explicit:
        return Path(explicit).expanduser()
    env_path = os.environ.get("CHAPPIE_DEDUP_ENGINE_BIN", "").strip()
    if env_path:
        return Path(env_path).expanduser()
    root = Path(__file__).resolve().parents[2]
    configured_target = os.environ.get("CARGO_TARGET_DIR", "").strip()
    if not configured_target:
        target_root = root / "rust_tools" / "chappie_dedup_engine" / "target"
    else:
        target_root = Path(configured_target).expanduser()
        if not target_root.is_absolute():
            target_root = (root / "rust_tools" / "chappie_dedup_engine" / target_root).resolve()
    candidate = target_root / "release" / "chappie_dedup_engine"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return candidate
    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Deduplicate training chunks")
    parser.add_argument("--input", default=str(INPUT_FILE), help="Input JSONL or directory")
    parser.add_argument("--output", default=str(OUTPUT_FILE), help="Output JSONL file")
    parser.add_argument(
        "--output-mode",
        choices=["single", "per-file"],
        default="single",
        help="Output mode: single JSONL or per-file JSONL",
    )
    parser.add_argument(
        "--output-dir",
        default="",
        help="Directory for per-file output (default: <output>/train_chunks_dedup)",
    )
    parser.add_argument(
        "--engine",
        choices=["python", "rust"],
        default="rust",
        help="Dedup engine (default: rust; python is an explicit override)",
    )
    parser.add_argument(
        "--engine-bin",
        default="",
        help="Path to external dedup engine binary",
    )
    return parser.parse_args()

# =========================
# MAIN
# =========================

def main():
    args = parse_args()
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
            output_dir = output_path.parent / "train_chunks_dedup"
        output_dir.mkdir(parents=True, exist_ok=True)

    if args.engine == "rust":
        bin_path = _resolve_rust_dedup_bin(args.engine_bin)
        if not bin_path or not bin_path.is_file() or not os.access(bin_path, os.X_OK):
            raise RuntimeError(
                "Rust dedup engine requested but binary not found. Build the default "
                "engine with scripts/bootstrap_chappie.py or pass --engine python "
                "explicitly."
            )
        else:
            cmd = [
                str(bin_path),
                "--input",
                str(input_path),
                "--output",
                str(output_path),
                "--output-mode",
                output_mode,
                "--min-chars",
                str(MIN_CHARS),
                "--shingle-size",
                str(SHINGLE_SIZE),
                "--jaccard-threshold",
                str(JACCARD_THRESHOLD),
            ]
            if output_mode == "per-file" and output_dir:
                cmd.extend(["--output-dir", str(output_dir)])
            subprocess.run(cmd, check=True)
            print("Done (rust engine).")
            return

    seen_hashes = set()
    shingle_sets = []

    kept = 0
    dropped_exact = 0
    dropped_near = 0

    out_handle: Optional[TextIO] = None
    if output_mode == "single":
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out_handle = output_path.open("w", encoding="utf-8")

    handles: Dict[str, TextIO] = {}
    opened: set[str] = set()

    for input_file in _iter_inputs(input_path):
        for item in load_jsonl(input_file):
            text = item.get("text", "")
            if not isinstance(text, str):
                continue
            text = text.strip()
            if len(text) < MIN_CHARS:
                continue

            norm = normalize(text)

            # --- Exact dedup
            h = sha1(norm)
            if h in seen_hashes:
                dropped_exact += 1
                continue
            seen_hashes.add(h)

            # --- Near dedup
            sh = set(shingles(norm))
            duplicate = False
            for prev in shingle_sets:
                if jaccard(sh, prev) >= JACCARD_THRESHOLD:
                    dropped_near += 1
                    duplicate = True
                    break

            if duplicate:
                continue

            shingle_sets.append(sh)
            payload = dict(item)
            payload["text"] = text

            if output_mode == "single" and out_handle:
                out_handle.write(_json_dumps(payload) + "\n")
            elif output_mode == "per-file" and output_dir:
                source_key = _extract_source(item, str(input_file))
                name = _safe_output_name(source_key)
                if name not in handles:
                    mode = "w" if name not in opened else "a"
                    handles[name] = (output_dir / name).open(mode, encoding="utf-8")
                    opened.add(name)
                handles[name].write(_json_dumps(payload) + "\n")
            kept += 1

    for handle in handles.values():
        handle.close()
    if out_handle:
        out_handle.close()

    print("-" * 80)
    print(f"Kept chunks:        {kept}")
    print(f"Dropped exact:      {dropped_exact}")
    print(f"Dropped near:       {dropped_near}")
    if output_mode == "per-file" and output_dir:
        print(f"Output dir:         {output_dir}")
    else:
        print(f"Output file:        {output_path}")
    print("Done.")

if __name__ == "__main__":
    main()
