#!/usr/bin/env python3
"""
Build deterministic teaching units from local text/markdown sources.
Produces JSONL with instruction/input/output records for offline training.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional

_DATA_CURATOR = Path(__file__).resolve().parents[1] / "custom-llm-lab" / "data_curator"
if str(_DATA_CURATOR) not in sys.path:
    sys.path.insert(0, str(_DATA_CURATOR))
from semantic_chunker import semantic_chunks


DEFAULT_ALLOWED_EXT = {".md", ".txt", ".rst", ".pdf"}
DEFAULT_MAX_FILE_BYTES = 8 * 1024 * 1024
# Keep the deterministic extractor's source window below the default output
# budget.  With the old 16k/4k defaults, ordinary 5--8k source files were
# silently converted into truncated teaching units and had to be routed to
# review.  A smaller window preserves complete extractive bullets while the
# larger output budget leaves room for bullet prefixes and line breaks.
DEFAULT_MAX_INPUT_CHARS = 4000
DEFAULT_MAX_OUTPUT_CHARS = 6000
DEFAULT_OVERLAP_CHARS = 400
_LIST_ITEM = re.compile(r"^(?:[-*+]\s+|•\s+|\d+[.)]\s+)(.+)$")


@dataclass
class Section:
    title: str
    body: str
    source: str
    source_path: str = ""
    source_file: str = ""
    source_sha256: str = ""
    extraction_method: str = ""


def _source_sha256(source: str) -> str:
    try:
        return hashlib.sha256(Path(source).read_bytes()).hexdigest()
    except OSError:
        return ""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build teaching units from local files.")
    parser.add_argument("--source", action="append", help="Source file or directory (repeatable)")
    parser.add_argument("--scan-index", help="Scan index JSONL with file paths")
    parser.add_argument("--input-jsonl", help="Input JSONL with text fields")
    parser.add_argument("--output", required=True, help="Output JSONL path")
    parser.add_argument("--allow-ext", action="append", help="Extra allowed extensions (e.g. .py)")
    parser.add_argument("--max-file-bytes", type=int, default=DEFAULT_MAX_FILE_BYTES)
    parser.add_argument("--min-chars", type=int, default=120)
    parser.add_argument("--max-input-chars", type=int, default=DEFAULT_MAX_INPUT_CHARS)
    parser.add_argument("--max-output-chars", type=int, default=DEFAULT_MAX_OUTPUT_CHARS)
    parser.add_argument("--overlap-chars", type=int, default=DEFAULT_OVERLAP_CHARS)
    parser.add_argument("--max-units", type=int, default=0)
    return parser.parse_args()


def _normalize_ext(value: str) -> str:
    ext = value.strip().lower()
    if not ext:
        return ""
    return ext if ext.startswith(".") else f".{ext}"


def _iter_paths_from_sources(sources: Iterable[str]) -> Iterable[Path]:
    for raw in sources:
        path = Path(raw).expanduser()
        if path.is_file():
            yield path
        elif path.is_dir():
            for child in path.rglob("*"):
                if child.is_file():
                    yield child


def _iter_paths_from_scan_index(path: Path) -> Iterable[Path]:
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            raw = payload.get("path")
            if not raw:
                continue
            yield Path(raw)


def _iter_texts_from_jsonl(path: Path) -> Iterable[Section]:
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            text = (
                payload.get("text")
                or payload.get("content")
                or payload.get("input")
                or ""
            )
            if not isinstance(text, str) or not text.strip():
                continue
            source = payload.get("source") or payload.get("path") or payload.get("source_path") or "jsonl"
            source_path = str(payload.get("source_path") or payload.get("path") or source)
            source_sha256 = str(payload.get("source_sha256") or "")
            if not source_sha256:
                source_sha256 = _source_sha256(source_path)
            yield Section(
                title="Extracted Text",
                body=text,
                source=str(source),
                source_path=source_path,
                source_file=str(payload.get("source_file") or Path(source_path).name),
                source_sha256=source_sha256,
                extraction_method=str(payload.get("extraction_method") or "jsonl_input"),
            )


def _read_text_file(path: Path, max_bytes: int) -> Optional[str]:
    try:
        if path.stat().st_size > max_bytes:
            return None
    except OSError:
        return None
    if path.suffix.lower() == ".pdf":
        return _extract_pdf_text(path)
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def _extract_pdf_text(path: Path) -> Optional[str]:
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


def _split_markdown_sections(text: str, source: str) -> List[Section]:
    sections: List[Section] = []
    current_title = None
    current_lines: List[str] = []

    for line in text.splitlines():
        match = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
        if match:
            if current_title and current_lines:
                sections.append(
                    Section(
                        title=current_title.strip(),
                        body="\n".join(current_lines).strip(),
                        source=source,
                        source_path=source,
                        source_file=Path(source).name,
                        source_sha256=_source_sha256(source),
                        extraction_method="markdown_local",
                    )
                )
            current_title = match.group(2).strip()
            current_lines = []
        else:
            current_lines.append(line)

    if current_title and current_lines:
        sections.append(
            Section(
                title=current_title.strip(),
                body="\n".join(current_lines).strip(),
                source=source,
                source_path=source,
                source_file=Path(source).name,
                source_sha256=_source_sha256(source),
                extraction_method="markdown_local",
            )
        )

    if not sections:
        sections.append(
            Section(
                title=Path(source).stem,
                body=text.strip(),
                source=source,
                source_path=source,
                source_file=Path(source).name,
                source_sha256=_source_sha256(source),
                extraction_method="local_text",
            )
        )
    return sections


def _split_plain_sections(text: str, source: str) -> List[Section]:
    text = text.strip()
    if not text:
        return []
    return [Section(title=Path(source).stem, body=text, source=source, source_path=source, source_file=Path(source).name, source_sha256=_source_sha256(source), extraction_method="local_text")]


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _note_parts(text: str) -> Iterable[str]:
    """Keep prose and explicit list items in source order."""

    def meaningful(part: str) -> bool:
        # Transcript/PDF extraction often turns page decoration into hundreds
        # of dot-only lines.  They carry no teaching content and can consume
        # the output budget, but NUL-only corruption must remain visible for
        # the quality gate instead of disappearing silently.
        return bool(re.search(r"\w", part, re.UNICODE)) or "\x00" in part

    lines: List[str] = []
    in_list_item = False

    def flush() -> Iterable[str]:
        block = "\n".join(lines).strip()
        if block:
            if in_list_item:
                if meaningful(block):
                    yield block
            else:
                yield from (part for part in _split_sentences(block) if meaningful(part))

    for line in text.split("\n"):
        match = _LIST_ITEM.match(line.strip())
        if match:
            yield from flush()
            lines = [match.group(1).strip()]
            in_list_item = True
        elif in_list_item and not line.strip():
            yield from flush()
            lines = []
            in_list_item = False
        else:
            lines.append(line)
    yield from flush()


def _readable_cut(text: str, max_chars: int) -> tuple[str, bool]:
    """Limit text without cutting through a line, sentence, or word."""
    text = text.strip()
    if max_chars <= 0 or len(text) <= max_chars:
        return text, False

    candidate = text[:max_chars]
    strong_boundaries = [
        candidate.rfind("\n"),
        candidate.rfind(". ") + 1,
        candidate.rfind("! ") + 1,
        candidate.rfind("? ") + 1,
        candidate.rfind("; ") + 1,
    ]
    cut = max(strong_boundaries)
    if cut <= 0:
        cut = candidate.rfind(" ")
    # Very short boundary fragments are less useful than the configured limit.
    if cut < max(1, int(max_chars * 0.6)):
        cut = max_chars
    elif text[cut:cut + 1] in ".!?;":
        cut += 1
    return text[:cut].rstrip(), True


def _extract_notes(text: str, max_chars: int) -> tuple[str, bool]:
    notes = "\n".join(f"- {part}" for part in _note_parts(text))
    return _readable_cut(notes, max_chars)


def _split_windows(text: str, max_chars: int, overlap_chars: int) -> List[str]:
    return [chunk["text"].strip() for chunk in semantic_chunks(text, max_chars, overlap_chars) if chunk["text"].strip()]


def _stable_source_id(section: Section) -> str:
    """Build a reproducible source identity without exposing full local paths."""

    source_key = section.source_sha256 or section.source_path or section.source
    payload = f"{source_key}\n{section.source_file or Path(section.source).name}"
    return f"src_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]}"


def _unit_provenance(
    section: Section,
    *,
    source_id: str,
    chunk_index: int,
    chunk_total: int,
    char_start: int,
    char_end: int,
    window_text: str,
) -> Dict[str, object]:
    source_file = section.source_file or Path(section.source).name
    source_hash = section.source_sha256 or ""
    citation = (
        f"{source_file} :: {section.title or 'default'} "
        f"[section_chars={char_start}-{char_end}]"
    )
    if source_hash:
        citation += f" sha256={source_hash}"
    unit_key = "|".join(
        (
            source_id,
            section.title or "default",
            str(chunk_index),
            str(chunk_total),
            str(char_start),
            str(char_end),
        )
    )
    return {
        "unit_id": f"unit_{hashlib.sha256(unit_key.encode('utf-8')).hexdigest()[:32]}",
        "source_id": source_id,
        "provenance_version": 1,
        "source_locator": {
            "kind": "section_char_range",
            "scope": "section_body",
            "section": section.title or "default",
            "char_start": char_start,
            "char_end": char_end,
        },
        "citation": citation,
        "source_excerpt_sha256": hashlib.sha256(window_text.encode("utf-8")).hexdigest(),
    }


def _iter_sections(
    *,
    input_jsonl: Optional[Path],
    scan_index: Optional[Path],
    sources: List[str],
    allowed_ext: set[str],
    max_file_bytes: int,
) -> Iterable[Section]:
    if input_jsonl and input_jsonl.exists():
        yield from _iter_texts_from_jsonl(input_jsonl)
        return

    paths: Iterable[Path] = []
    if scan_index and scan_index.exists():
        paths = _iter_paths_from_scan_index(scan_index)
    elif sources:
        paths = _iter_paths_from_sources(sources)

    for path in paths:
        if not path.exists():
            continue
        if allowed_ext and path.suffix.lower() not in allowed_ext:
            continue
        content = _read_text_file(path, max_file_bytes)
        if not content:
            continue
        source = str(path)
        if path.suffix.lower() == ".md":
            yield from _split_markdown_sections(content, source)
        else:
            yield from _split_plain_sections(content, source)


def build_units(
    sections: Iterable[Section],
    *,
    min_chars: int,
    max_input_chars: int,
    max_output_chars: int,
    overlap_chars: int,
    max_units: int,
) -> List[Dict[str, str]]:
    units: List[Dict[str, str]] = []
    for section in sections:
        body = section.body.strip()
        if len(body) < min_chars:
            continue
        candidates: List[tuple[dict, str, bool]] = []
        for window in semantic_chunks(
            body,
            max_input_chars,
            overlap_chars,
            min_chunk_chars=min_chars,
        ):
            window_text = window["text"].strip()
            if len(window_text) < min_chars:
                continue
            notes, notes_truncated = _extract_notes(window_text, max_output_chars)
            if not notes:
                continue
            candidates.append((window, notes, notes_truncated))
        chunk_total = len(candidates)
        source_id = _stable_source_id(section)
        for idx, (window, notes, notes_truncated) in enumerate(candidates, start=1):
            window_text = window["text"].strip()
            instruction = (
                "Extract key facts from the source excerpt as bullet points. "
                "Use exact terminology from the text and do not add new information."
            )
            record = {
                "instruction": instruction,
                "input": window_text,
                "output": notes,
                "source": section.source,
                "section": section.title,
                "source_excerpt": window_text,
            }
            record["chunk_index"] = idx
            record["chunk_total"] = chunk_total
            record["char_start"] = window["char_start"]
            record["char_end"] = window["char_end"]
            record["source_path"] = section.source_path or section.source
            record["source_file"] = section.source_file or Path(section.source).name
            record["source_sha256"] = section.source_sha256
            record["extraction_method"] = section.extraction_method or "local_text"
            record["repair_status"] = "unchanged"
            record["input_boundary_safe"] = bool(window.get("boundary_safe", False))
            record["output_boundary_safe"] = True
            record["output_truncated"] = notes_truncated
            if notes_truncated:
                record["output_truncation_reason"] = "max_output_chars"
            record.update(
                _unit_provenance(
                    section,
                    source_id=source_id,
                    chunk_index=idx,
                    chunk_total=chunk_total,
                    char_start=int(window["char_start"]),
                    char_end=int(window["char_end"]),
                    window_text=window_text,
                )
            )
            units.append(record)
            if max_units and len(units) >= max_units:
                break
        if max_units and len(units) >= max_units:
            break
    return units


def main() -> None:
    args = parse_args()
    allow_ext = set(DEFAULT_ALLOWED_EXT)
    if args.allow_ext:
        allow_ext |= {_normalize_ext(ext) for ext in args.allow_ext if ext}

    if not args.source and not args.scan_index and not args.input_jsonl:
        raise SystemExit("Provide --source, --scan-index, or --input-jsonl.")

    sections = _iter_sections(
        input_jsonl=Path(args.input_jsonl) if args.input_jsonl else None,
        scan_index=Path(args.scan_index) if args.scan_index else None,
        sources=args.source or [],
        allowed_ext=allow_ext,
        max_file_bytes=args.max_file_bytes,
    )

    units = build_units(
        sections,
        min_chars=args.min_chars,
        max_input_chars=args.max_input_chars,
        max_output_chars=args.max_output_chars,
        overlap_chars=args.overlap_chars,
        max_units=args.max_units,
    )

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for unit in units:
            handle.write(json.dumps(unit, ensure_ascii=False) + "\n")

    print(f"[Teach] Wrote {len(units)} teaching units -> {output_path}")


if __name__ == "__main__":
    main()
