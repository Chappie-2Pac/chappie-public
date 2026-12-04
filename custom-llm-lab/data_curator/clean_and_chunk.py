#!/usr/bin/env python3
import argparse
import hashlib
import json
import re
import os
import subprocess
from pathlib import Path
from typing import Dict, Iterator, List, Optional, TextIO

AutoTokenizer = None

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

# ---------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------

INPUT_FILE = Path("extracted_text.jsonl")
OUTPUT_FILE = Path("train_chunks.jsonl")

TOKENIZER_NAME = "mistralai/Mistral-7B-Instruct-v0.3"

CHUNK_SIZE = 1024
OVERLAP = 128
MIN_TOKENS = 50   # allow short but meaningful docs

CODE_EXTENSIONS = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".jsx": "javascript",
    ".java": "java",
    ".kt": "kotlin",
    ".scala": "scala",
    ".go": "go",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".php": "php",
    ".lua": "lua",
    ".sh": "shell",
    ".ps1": "powershell",
    ".sql": "sql",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".cfg": "ini",
    ".json": "json",
}

CODE_MAX_LINES = 220
CODE_OVERLAP_LINES = 40

# ---------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------

def _resolve_rust_chunk_bin(explicit: str) -> Optional[Path]:
    if explicit:
        return Path(explicit).expanduser()
    env_path = os.environ.get("CHAPPIE_CHUNK_ENGINE_BIN", "").strip()
    if env_path:
        return Path(env_path).expanduser()
    root = Path(__file__).resolve().parents[2]
    configured_target = os.environ.get("CARGO_TARGET_DIR", "").strip()
    if not configured_target:
        target_root = root / "rust_tools" / "chappie_chunk_engine" / "target"
    else:
        target_root = Path(configured_target).expanduser()
        if not target_root.is_absolute():
            target_root = (root / "rust_tools" / "chappie_chunk_engine" / target_root).resolve()
    candidate = target_root / "release" / "chappie_chunk_engine"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return candidate
    return None


def load_jsonl(path: Path) -> Iterator[dict]:
    # Invalid UTF-8 is input corruption, not content to discard.  Let the
    # caller fail closed instead of silently shifting records and provenance.
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield _json_loads(line)
            except Exception:
                continue


def extract_text(item: dict) -> Optional[str]:
    """
    Support multiple extractor formats
    """
    if "extracted_text" in item and isinstance(item["extracted_text"], str):
        return item["extracted_text"]
    if "text" in item and isinstance(item["text"], str):
        return item["text"]
    return None


def extract_source(item: dict, fallback: str) -> str:
    for key in ("source_path", "path", "source_name", "name"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return fallback


def _resolve_language(item: dict, source_key: str) -> str:
    value = item.get("language")
    if isinstance(value, str) and value.strip():
        return value.strip().lower()
    ext = Path(source_key).suffix.lower()
    return CODE_EXTENSIONS.get(ext, "")


def clean_text(text: str) -> str:
    if "\x00" in text or "\ufffd" in text:
        return ""
    text = text.lstrip("\ufeff")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def clean_code(text: str) -> str:
    if "\x00" in text or "\ufffd" in text:
        return ""
    text = text.lstrip("\ufeff")
    text = re.sub(r"\r\n?", "\n", text)
    return text.rstrip()


def chunk_tokens(tokens: List[int]) -> List[List[int]]:
    chunks = []
    start = 0
    n = len(tokens)

    while start < n:
        end = start + CHUNK_SIZE
        chunk = tokens[start:end]

        if len(chunk) < MIN_TOKENS:
            break

        chunks.append(chunk)
        start += CHUNK_SIZE - OVERLAP

    return chunks


def _is_code_boundary(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if stripped.startswith(("#", "//")):
        return True
    if re.match(r"^(def|class|function|func|struct|enum)\b", stripped):
        return True
    if re.match(r"^(public|private|protected|static|async)\b", stripped):
        return True
    if stripped.endswith("{"):
        return True
    return False


def _split_code_lines(text: str, max_lines: int, overlap_lines: int) -> List[str]:
    lines = text.splitlines()
    if not lines:
        return []
    max_lines = max(1, max_lines)
    overlap_lines = max(0, min(overlap_lines, max_lines - 1))

    chunks: List[str] = []
    start = 0
    total_lines = len(lines)
    min_block = min(20, max_lines)

    while start < total_lines:
        end = min(start + max_lines, total_lines)
        if end < total_lines:
            for idx in range(end - 1, start + min_block, -1):
                if _is_code_boundary(lines[idx]):
                    end = idx
                    break
        chunk = "\n".join(lines[start:end]).strip()
        if chunk:
            chunks.append(chunk)
        next_start = end - overlap_lines
        if next_start <= start:
            next_start = end
        start = next_start
    return chunks


def _safe_output_name(value: str) -> str:
    raw = value or "source"
    stem = Path(raw).stem or raw
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_"}) else "_" for ch in stem).strip("_")
    if not safe:
        safe = "source"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{safe}_{digest}.jsonl"


def _chunk_payload(
    item: dict,
    *,
    text: str,
    source_key: str,
    language: str,
    chunk_index: int,
    chunk_total: int,
) -> dict:
    """Build a chunk without dropping source provenance.

    ``extract_content.py`` already emits provenance and, for larger sources,
    an upstream chunk index.  Keep that information under explicit names while
    assigning a fresh index for the tokenizer chunk produced here.  The
    teaching extractor can then distinguish nested chunks during resume.
    """

    payload = {
        key: item[key]
        for key in (
            "name",
            "path",
            "source_file",
            "source_sha256",
            "extraction_method",
            "type",
            "raw_extracted_sha256",
            "normalization_report",
        )
        if key in item and item[key] is not None
    }
    original_chunk_index = item.get("chunk_index")
    original_chunk_total = item.get("chunk_total") or item.get("chunk_count")
    if original_chunk_index is not None:
        payload["source_chunk_index"] = original_chunk_index
    if original_chunk_total is not None:
        payload["source_chunk_total"] = original_chunk_total
    # The input may already be a semantically chunked record.  Its char range
    # belongs to that parent record and must not be copied as if it described
    # this newly tokenizer/code-chunked text.
    if item.get("char_start") is not None:
        payload["source_chunk_char_start"] = item["char_start"]
    if item.get("char_end") is not None:
        payload["source_chunk_char_end"] = item["char_end"]
    if isinstance(item.get("source_locator"), dict):
        locator = item["source_locator"]
        if "char_start" in locator or "char_end" in locator:
            payload["source_chunk_locator"] = locator
    payload["chunk_span_scope"] = "input_record_text"
    # Keep the remaining parent evidence under the same namespace as the
    # parent range.  Rust and Python must expose the same nested provenance;
    # otherwise switching engines silently loses the citation/hash that lets
    # a reviewer identify the parent excerpt.
    if item.get("citation") is not None:
        payload["source_chunk_citation"] = item["citation"]
    if item.get("source_excerpt_sha256") is not None:
        payload["source_chunk_excerpt_sha256"] = item["source_excerpt_sha256"]
    payload.update(
        {
            "text": text,
            "source_path": source_key,
            "source_file": item.get("source_file") or Path(source_key).name,
            "chunk_index": int(chunk_index),
            "chunk_total": int(chunk_total),
        }
    )
    if language:
        payload["language"] = language
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Clean and chunk extracted text")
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
        help="Directory for per-file output (default: <output>/train_chunks)",
    )
    parser.add_argument(
        "--engine",
        choices=["python", "rust"],
        default="rust",
        help="Chunking engine (default: rust; python is an explicit override)",
    )
    parser.add_argument(
        "--engine-bin",
        default="",
        help="Path to external chunk engine binary",
    )
    parser.add_argument(
        "--allow-download",
        action="store_true",
        help="Allow the Python fallback to download the tokenizer explicitly",
    )
    parser.add_argument(
        "--code-max-lines",
        type=int,
        default=CODE_MAX_LINES,
        help="Max lines per code chunk (default: 220)",
    )
    parser.add_argument(
        "--code-overlap-lines",
        type=int,
        default=CODE_OVERLAP_LINES,
        help="Line overlap between code chunks (default: 40)",
    )
    return parser.parse_args()


# ---------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------

def _iter_inputs(input_path: Path) -> List[Path]:
    if input_path.is_dir():
        return sorted(input_path.glob("*.jsonl"))
    return [input_path]


def _get_handle(
    handles: Dict[str, TextIO],
    opened: set[str],
    output_dir: Path,
    key: str,
) -> TextIO:
    path = output_dir / _safe_output_name(key)
    if key not in handles:
        mode = "w" if key not in opened else "a"
        handles[key] = path.open(mode, encoding="utf-8")
        opened.add(key)
    return handles[key]


def main():
    args = parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)
    if not input_path.exists():
        raise FileNotFoundError(input_path)

    total_docs = 0
    written_chunks = 0

    output_mode = args.output_mode
    output_dir: Optional[Path] = None
    if output_mode == "per-file":
        if args.output_dir:
            output_dir = Path(args.output_dir).expanduser()
        else:
            output_dir = output_path.parent / "train_chunks"
        output_dir.mkdir(parents=True, exist_ok=True)

    if args.engine == "rust":
        bin_path = _resolve_rust_chunk_bin(args.engine_bin)
        if not bin_path or not bin_path.is_file() or not os.access(bin_path, os.X_OK):
            raise RuntimeError(
                "Rust chunk engine requested but binary not found. Build the default "
                "engine with scripts/bootstrap_chappie.py or pass --engine python "
                "explicitly."
            )
        else:
            tokenizer_arg = TOKENIZER_NAME
            env_tokenizer = os.environ.get("CHAPPIE_TOKENIZER_JSON") or os.environ.get(
                "CHAPPIE_TOKENIZER_PATH"
            )
            if env_tokenizer:
                tokenizer_arg = env_tokenizer
            tokenizer_path = Path(tokenizer_arg).expanduser()
            if tokenizer_path.is_file():
                print(f"Tokenizer: {tokenizer_path}")
            else:
                print(
                    "Rust chunk engine has no local tokenizer; using its deterministic "
                    "whitespace fallback. Set CHAPPIE_TOKENIZER_JSON for model-token "
                    "boundaries."
                )
            print(f"Chunk size: {CHUNK_SIZE}")
            print(f"Overlap: {OVERLAP}")
            print("-" * 80)
            cmd = [
                str(bin_path),
                "--input",
                str(input_path),
                "--output",
                str(output_path),
                "--output-mode",
                output_mode,
                "--chunk-size",
                str(CHUNK_SIZE),
                "--overlap",
                str(OVERLAP),
                "--min-tokens",
                str(MIN_TOKENS),
            ]
            if tokenizer_path.is_file():
                cmd.extend(["--tokenizer", str(tokenizer_path)])
            if output_mode == "per-file" and output_dir:
                cmd.extend(["--output-dir", str(output_dir)])
            subprocess.run(cmd, check=True)
            print("Done (rust engine).")
            return

    env_tokenizer = os.environ.get("CHAPPIE_TOKENIZER_JSON") or os.environ.get(
        "CHAPPIE_TOKENIZER_PATH"
    )
    tokenizer_source = TOKENIZER_NAME
    if env_tokenizer:
        tokenizer_path = Path(env_tokenizer).expanduser()
        if not tokenizer_path.is_file():
            raise FileNotFoundError(
                "Python chunk fallback requires a local tokenizer.json; "
                f"configured path does not exist: {tokenizer_path}"
            )
        # Transformers loads the tokenizer configuration from the containing
        # directory; the Rust engine consumes tokenizer.json directly.
        tokenizer_source = str(tokenizer_path.parent.resolve())
    try:
        tokenizer_class = AutoTokenizer
        if tokenizer_class is None:
            from transformers import AutoTokenizer as tokenizer_class

        tokenizer = tokenizer_class.from_pretrained(
            tokenizer_source,
            use_fast=True,
            local_files_only=not args.allow_download,
        )
    except Exception as exc:
        download_hint = " or pass --allow-download explicitly"
        raise RuntimeError(
            "Python chunk fallback could not load a local tokenizer. "
            "Provide --pipeline-chunk-tokenizer-json/CHAPPIE_TOKENIZER_JSON"
            f"{download_hint}."
        ) from exc
    print(f"Tokenizer: {tokenizer_source}")
    print(f"Chunk size: {CHUNK_SIZE}")
    print(f"Overlap: {OVERLAP}")
    print("-" * 80)

    out_handle: Optional[TextIO] = None
    if output_mode == "single":
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out_handle = output_path.open("w", encoding="utf-8")

    handles: Dict[str, TextIO] = {}
    opened: set[str] = set()

    input_files = _iter_inputs(input_path)
    code_max_lines = int(args.code_max_lines or CODE_MAX_LINES)
    code_overlap_lines = int(args.code_overlap_lines or CODE_OVERLAP_LINES)
    doc_index = 0
    quarantined_integrity = 0
    for input_file in input_files:
        for item in load_jsonl(input_file):
            raw_text = extract_text(item)
            if not raw_text:
                continue

            raw_text = raw_text.strip()
            if not raw_text:
                continue
            if "\x00" in raw_text or "\ufffd" in raw_text:
                quarantined_integrity += 1
                continue

            source_key = extract_source(item, str(input_file))
            language = _resolve_language(item, source_key)
            is_code = bool(language) or item.get("type") == "code"

            if is_code:
                text = clean_code(raw_text)
                if not text:
                    continue
                chunks = _split_code_lines(text, code_max_lines, code_overlap_lines)
                if not chunks:
                    continue
                if doc_index < 5:
                    print(
                        f"[DEBUG] doc={doc_index} "
                        f"code_lines={len(text.splitlines())} "
                        f"name={item.get('name', 'N/A')}"
                    )
                chunk_total = len(chunks)
                for idx, chunk_text in enumerate(chunks, start=1):
                    payload = _chunk_payload(
                        item,
                        text=chunk_text,
                        source_key=source_key,
                        language=language or "unknown",
                        chunk_index=idx,
                        chunk_total=chunk_total,
                    )
                    if output_mode == "single" and out_handle:
                        out_handle.write(_json_dumps(payload) + "\n")
                    elif output_mode == "per-file" and output_dir:
                        handle = _get_handle(handles, opened, output_dir, source_key)
                        handle.write(_json_dumps(payload) + "\n")
                    written_chunks += 1
            else:
                text = clean_text(raw_text)
                if not text:
                    continue

                tokens = tokenizer.encode(text, add_special_tokens=False)

                if doc_index < 5:
                    print(
                        f"[DEBUG] doc={doc_index} "
                        f"chars={len(text)} tokens={len(tokens)} "
                        f"name={item.get('name', 'N/A')}"
                    )

                if len(tokens) < MIN_TOKENS:
                    continue

                chunks = chunk_tokens(tokens)

                chunk_total = len(chunks)
                for idx, chunk_ids in enumerate(chunks, start=1):
                    chunk_text = tokenizer.decode(
                        chunk_ids, skip_special_tokens=True
                    )

                    payload = _chunk_payload(
                        item,
                        text=chunk_text,
                        source_key=source_key,
                        language=language,
                        chunk_index=idx,
                        chunk_total=chunk_total,
                    )
                    if output_mode == "single" and out_handle:
                        out_handle.write(_json_dumps(payload) + "\n")
                    elif output_mode == "per-file" and output_dir:
                        handle = _get_handle(handles, opened, output_dir, source_key)
                        handle.write(_json_dumps(payload) + "\n")
                    written_chunks += 1

            total_docs += 1
            doc_index += 1

    for handle in handles.values():
        handle.close()
    if out_handle:
        out_handle.close()

    print("-" * 80)
    print(f"Documents processed: {total_docs}")
    print(f"Chunks written:      {written_chunks}")
    print(f"Sources quarantined:  {quarantined_integrity}")
    if output_mode == "per-file" and output_dir:
        print(f"Output dir:          {output_dir}")
    else:
        print(f"Output file:         {output_path}")
    print("Done.")


if __name__ == "__main__":
    main()
