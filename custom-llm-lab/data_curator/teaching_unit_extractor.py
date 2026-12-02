import json
import uuid
import time
import argparse
import hashlib
import os
import requests
from pathlib import Path
from tqdm import tqdm
from typing import Optional

from network_guard import guard_url

# ==============================
# CONFIG
# ==============================
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = os.environ.get("CHAPPIE_OLLAMA_MODEL", "mistral").strip() or "mistral"

INPUT_FILE = Path("extracted_text.jsonl")
OUTPUT_FILE = Path("teaching_units.jsonl")

MAX_CHARS = 12000
SOURCE_EXCERPT_CHARS = 2000
SLEEP_BETWEEN = 0.3
RETRY_LIMIT = 3
try:
    OLLAMA_TIMEOUT_SECONDS = max(
        1.0, float(os.environ.get("CHAPPIE_OLLAMA_TIMEOUT_SECONDS", "120"))
    )
except ValueError:
    OLLAMA_TIMEOUT_SECONDS = 120.0


# ==============================
# PROMPTS
# ==============================
SYSTEM_PROMPT = """
You are an expert AI engineering educator.

Extract structured TEACHING UNITS from technical content.

Return ONLY valid JSON.
Each teaching unit MUST be a JSON object.
"""

USER_PROMPT_TEMPLATE = """
Extract teaching units from the following content.

Each teaching unit must contain:
- type (Concept, Mechanism, Procedure, Comparison, Design, Debug, Meta)
- topic
- core_idea
- difficulty (beginner | intermediate | advanced)
- why_it_matters
- key_points (list of concrete facts from the text)
- suggested_tools (list)
- suggested_languages (list)
- hardware_relevance (list)

Return a JSON ARRAY of objects. No prose.

CONTENT:
<<<TEXT>>>
"""


# ==============================
# HELPERS
# ==============================
def call_ollama(prompt: str, *, timeout: Optional[float] = None) -> str:
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "system": SYSTEM_PROMPT,
        "stream": False,
    }
    r = requests.post(
        OLLAMA_URL,
        json=payload,
        timeout=OLLAMA_TIMEOUT_SECONDS if timeout is None else timeout,
        allow_redirects=False,
    )
    r.raise_for_status()
    return r.json()["response"]


def safe_json_load(text: str):
    try:
        return json.loads(text)
    except Exception:
        start = text.find("[")
        end = text.rfind("]")
        if start != -1 and end != -1:
            try:
                return json.loads(text[start:end + 1])
            except Exception:
                return None
    return None


def valid_unit(u):
    """Reject malformed model objects before they become training units.

    The extractor remains intentionally permissive about optional tool and
    hardware fields so that a later human/quality pass can review them.  The
    minimum teaching contract from the prompt must nevertheless be present;
    presence of a JSON key alone is not evidence of a usable unit.
    """

    if not isinstance(u, dict):
        return False
    required_text = ("type", "topic", "core_idea", "why_it_matters")
    if any(not isinstance(u.get(key), str) or not u[key].strip() for key in required_text):
        return False
    key_points = u.get("key_points")
    if isinstance(key_points, list):
        if not any(str(item).strip() for item in key_points):
            return False
    elif not isinstance(key_points, str) or not key_points.strip():
        return False
    unit_type = u.get("type")
    core_idea = u.get("core_idea")
    return (
        isinstance(unit_type, str)
        and bool(unit_type.strip())
        and isinstance(core_idea, str)
        and bool(core_idea.strip())
    )


# ==============================
# RESUME HELPERS
# ==============================
def _index_component(value: object) -> Optional[str]:
    """Normalize a chunk index without letting malformed metadata abort resume."""

    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    signed_digits = raw.lstrip("+-")
    if signed_digits.isdigit():
        return str(int(raw))
    # Keep unusual legacy values deterministic while preventing arbitrary
    # metadata from becoming part of the composite key syntax.
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _source_key(
    source_path: str,
    chunk_index: Optional[int],
    *,
    source_chunk_index: Optional[int] = None,
    text: str = "",
) -> str:
    """Build a stable resume key for flat and nested chunk streams.

    Older Rust binaries emitted no chunk index at all.  A content digest keeps
    those records resumable without collapsing every chunk of a source into
    the first one.  Newer chunkers also retain the upstream index when a
    source was already semantically chunked before tokenizer chunking.
    """

    parts = [source_path]
    source_component = _index_component(source_chunk_index)
    if source_component is not None:
        parts.append(f"source_chunk_{source_component}")
    chunk_component = _index_component(chunk_index)
    if chunk_component is not None:
        parts.append(f"chunk_{chunk_component}")
    elif text:
        parts.append(f"text_{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}")
    return "::".join(parts)


def _provenance_from_extracted_item(
    item: dict,
    source_path: str,
    *,
    chunk_index: object = None,
    chunk_count: object = None,
    source_chunk_index: object = None,
    unit_index: int = 1,
    source_excerpt: str = "",
) -> dict:
    """Carry stable, auditable provenance into every generated unit.

    The model output itself is not a stable identifier: retries and model
    implementations can change it.  Unit identity therefore derives only
    from the source identity, chunk coordinates, and deterministic output
    position within that chunk.
    """
    source_file = item.get("source_file") or item.get("name") or Path(source_path).name
    source_path_value = str(source_path).strip()
    source_file_value = str(source_file).strip() or Path(source_path_value).name
    source_hash = item.get("source_sha256") or ""
    if not source_hash:
        candidate = Path(source_path_value)
        if candidate.is_file():
            try:
                source_hash = hashlib.sha256(candidate.read_bytes()).hexdigest()
            except OSError:
                source_hash = ""
    extraction_method = str(
        item.get("extraction_method") or "jsonl_chunk"
    ).strip()
    source_key = source_hash or source_path_value or source_file_value
    source_payload = source_key + "\n" + source_file_value
    source_id = f"src_{hashlib.sha256(source_payload.encode('utf-8')).hexdigest()[:24]}"
    chunk_component = _index_component(chunk_index) or "unknown"
    source_chunk_component = _index_component(source_chunk_index) or "none"
    try:
        unit_component = str(max(1, int(unit_index)))
    except (TypeError, ValueError):
        unit_component = "1"
    unit_key = "|".join(
        (source_id, source_chunk_component, chunk_component, unit_component)
    )
    excerpt_hash = hashlib.sha256((source_excerpt or "").encode("utf-8")).hexdigest()
    chunk_label = f"chunk {chunk_component}"
    if chunk_count is not None:
        chunk_label += f"/{_index_component(chunk_count) or '?'}"
    if source_chunk_index is not None:
        chunk_label += f", source-chunk {_index_component(source_chunk_index) or '?'}"
    citation = f"{source_file_value} :: {chunk_label}"
    if source_hash:
        citation += f" sha256={source_hash}"
    return {
        "unit_id": f"unit_{hashlib.sha256(unit_key.encode('utf-8')).hexdigest()[:32]}",
        "source_id": source_id,
        "provenance_version": 1,
        "source_file": source_file_value,
        "source_path": source_path_value,
        "source_sha256": source_hash,
        "extraction_method": extraction_method,
        "source_locator": {
            "kind": "source_chunk",
            "scope": "extracted_text",
            "chunk_index": chunk_index,
            "chunk_total": chunk_count,
            "source_chunk_index": source_chunk_index,
        },
        "citation": citation,
        "source_excerpt_sha256": excerpt_hash,
    }


# ==============================
# MAIN
# ==============================
def _parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        default=str(INPUT_FILE),
        help="Input JSONL file or directory (default: extracted_text.jsonl)",
    )
    parser.add_argument(
        "--output",
        default=str(OUTPUT_FILE),
        help="Output teaching-unit JSONL file (default: teaching_units.jsonl)",
    )
    parser.add_argument(
        "--model",
        default=MODEL_NAME,
        help="Ollama model name (default: CHAPPIE_OLLAMA_MODEL or mistral)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=OLLAMA_TIMEOUT_SECONDS,
        help="Per-request Ollama timeout in seconds (default: 120)",
    )
    return parser.parse_args(argv)


def _iter_input_files(input_path: Path) -> list[Path]:
    if input_path.is_dir():
        return sorted(input_path.glob("*.jsonl"))
    return [input_path]


def main(argv: Optional[list[str]] = None):
    args = _parse_args(argv)
    input_path = Path(args.input).expanduser()
    output_path = Path(args.output).expanduser()
    input_files = _iter_input_files(input_path)
    if not input_path.exists():
        raise FileNotFoundError(f"Missing teaching input: {input_path}")
    if not input_files:
        raise FileNotFoundError(f"No JSONL teaching input files found in: {input_path}")

    global MODEL_NAME, OLLAMA_URL, OLLAMA_TIMEOUT_SECONDS
    MODEL_NAME = str(args.model or MODEL_NAME).strip() or "mistral"
    OLLAMA_TIMEOUT_SECONDS = max(1.0, float(args.timeout))
    OLLAMA_URL = guard_url(
        OLLAMA_URL, context="custom_llm_lab_teaching_unit_extractor"
    )

    processed_sources: set[str] = set()
    if output_path.exists():
        with output_path.open("r", encoding="utf-8") as f:
            for line in f:
                try:
                    payload = json.loads(line)
                    src_path = payload.get("source_path")
                    if not src_path:
                        continue
                    chunk_index = payload.get("chunk_index")
                    source_chunk_index = payload.get("source_chunk_index")
                    processed_sources.add(
                        _source_key(
                            src_path,
                            chunk_index,
                            source_chunk_index=source_chunk_index,
                            text=str(
                                payload.get("source_excerpt") or payload.get("text") or ""
                            ).strip()[:SOURCE_EXCERPT_CHARS],
                        )
                    )
                except Exception:
                    pass

    output_path.parent.mkdir(parents=True, exist_ok=True)
    out = output_path.open("a", encoding="utf-8")

    written = 0
    skipped_docs = 0
    eligible_docs = 0

    for input_file in input_files:
        with input_file.open("r", encoding="utf-8") as f:
            for idx, line in enumerate(tqdm(f, desc=f"Teaching Unit Extraction: {input_file.name}")):
                if not line.strip():
                    continue
                item = json.loads(line)
                src_path = item.get("path") or item.get("source_path")
                chunk_index = item.get("chunk_index")
                chunk_count = item.get("chunk_count") or item.get("chunk_total")
                if not src_path:
                    continue

                source_chunk_index = item.get("source_chunk_index")
                resume_key = _source_key(
                    src_path,
                    chunk_index,
                    source_chunk_index=source_chunk_index,
                    text=str(item.get("text") or "").strip()[:SOURCE_EXCERPT_CHARS],
                )
                if resume_key in processed_sources:
                    continue

                text = item.get("text", "").strip()
                if len(text) < 300:
                    skipped_docs += 1
                    continue

                eligible_docs += 1
                text = text[:MAX_CHARS]
                prompt = USER_PROMPT_TEMPLATE.replace("<<<TEXT>>>", text)

                parsed = None
                for _ in range(RETRY_LIMIT):
                    try:
                        raw = call_ollama(prompt)
                        parsed = safe_json_load(raw)
                        if isinstance(parsed, list):
                            break
                    except Exception:
                        time.sleep(1)

                if not isinstance(parsed, list):
                    skipped_docs += 1
                    continue

                units_written = 0
                for unit_index, unit in enumerate(parsed, start=1):
                    if not valid_unit(unit):
                        continue

                    record = {
                        "id": str(uuid.uuid4()),
                        "type": unit.get("type"),
                        "topic": unit.get("topic"),
                        "core_idea": unit.get("core_idea"),
                        "difficulty": unit.get("difficulty"),
                        "why_it_matters": unit.get("why_it_matters"),
                        "key_points": unit.get("key_points", []),
                        "tools": unit.get("suggested_tools", []),
                        "languages": unit.get("suggested_languages", []),
                        "hardware_relevance": unit.get("hardware_relevance", []),
                        "source_excerpt": text[:SOURCE_EXCERPT_CHARS].strip(),
                        "confidence": 0.5,
                    }
                    record.update(
                        _provenance_from_extracted_item(
                            item,
                            str(src_path),
                            chunk_index=chunk_index,
                            chunk_count=chunk_count,
                            source_chunk_index=source_chunk_index,
                            unit_index=unit_index,
                            source_excerpt=text[:SOURCE_EXCERPT_CHARS].strip(),
                        )
                    )
                    if chunk_index is not None:
                        record["chunk_index"] = int(chunk_index)
                    if chunk_count is not None:
                        record["chunk_count"] = int(chunk_count)
                    if source_chunk_index is not None:
                        record["source_chunk_index"] = int(source_chunk_index)

                    out.write(json.dumps(record, ensure_ascii=False) + "\n")
                    written += 1
                    units_written += 1

                if units_written:
                    processed_sources.add(resume_key)
                else:
                    skipped_docs += 1
                time.sleep(SLEEP_BETWEEN)

    out.close()

    print("--------------------------------------------------")
    print(f"Teaching units written: {written}")
    print(f"Documents skipped:      {skipped_docs}")
    print(f"Output:                {output_path}")
    if eligible_docs and written == 0:
        raise RuntimeError(
            "Ollama extractor produced no valid teaching units for eligible input; "
            "review the model, timeout, and response format."
        )
    print("Done.")


if __name__ == "__main__":
    main()
