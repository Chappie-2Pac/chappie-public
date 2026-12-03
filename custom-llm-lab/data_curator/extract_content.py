#!/usr/bin/env python3
"""
extract_contents.py

Extracts text from training candidate files.
"""

import argparse
import hashlib
import json
import logging
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

try:
    from semantic_chunker import semantic_chunks
except ImportError:  # pragma: no cover - direct/package import compatibility
    from .semantic_chunker import semantic_chunks

# PDF extraction heuristics.
PDF_BAD_CHAR_RATIO = 0.003
PDF_BAD_CHAR_MIN = 3
KNOWN_WATERMARK_RE = re.compile(r"(?:enrichmentors|growing through excellence)", re.I)
PAGE_NUMBER_RE = re.compile(r"^\s*(?:page\s+)?\d+(?:\s*/\s*\d+)?\s*$", re.I)

# =========================
# EXTRACTORS
# =========================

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


@contextmanager
def _suppress_pdfminer_warnings() -> None:
    logger = logging.getLogger("pdfminer")
    previous_level = logger.level
    previous_propagate = logger.propagate
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    try:
        yield
    finally:
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate


def _extract_pdf_pdfminer(path: Path) -> Optional[str]:
    from pdfminer.high_level import extract_text
    with _suppress_pdfminer_warnings():
        return extract_text(path)


def _extract_pdf_pdftotext(path: Path) -> tuple[Optional[str], Optional[str]]:
    binary = shutil.which("pdftotext")
    if not binary:
        return None, "pdftotext_not_available"
    cmd = [binary, "-layout", "-enc", "UTF-8", str(path), "-"]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        error = result.stderr.strip() or "pdftotext_failed"
        return None, error
    text = result.stdout or ""
    if not text.strip():
        return None, "pdftotext_empty"
    return text, None


def _extract_pdf_ocr(path: Path, *, ocr_language: str) -> tuple[Optional[str], Optional[str]]:
    binary = shutil.which("ocrmypdf")
    if not binary:
        return None, "ocrmypdf_not_available"
    with tempfile.TemporaryDirectory() as tmpdir:
        sidecar = Path(tmpdir) / "ocr.txt"
        output_pdf = Path(tmpdir) / "ocr.pdf"
        cmd = [binary, "--force-ocr", "--sidecar", str(sidecar)]
        if ocr_language:
            cmd.extend(["-l", ocr_language])
        cmd.extend([str(path), str(output_pdf)])
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode != 0:
            error = result.stderr.strip() or "ocrmypdf_failed"
            return None, error
        if not sidecar.exists():
            return None, "ocr_sidecar_missing"
        text = sidecar.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            return None, "ocr_empty"
        return text, None


def _error_entry(
    path: Path,
    *,
    stage: str,
    error: str,
    fallback: Optional[str] = None,
    details: Optional[dict] = None,
) -> dict:
    payload = {
        "path": str(path),
        "type": "pdf",
        "stage": stage,
        "error": error,
        # A report is initially unresolved.  extract_pdf marks all reports
        # recovered when a later extractor produced usable text.  Keeping the
        # distinction in the JSONL report prevents a successful OCR fallback
        # from looking like a failed pipeline step.
        "recovered": False,
    }
    if fallback:
        payload["fallback"] = fallback
    if details:
        payload["details"] = details
    return payload


def _finalize_pdf_reports(reports: list[dict], *, recovered: bool) -> None:
    """Mark intermediate PDF diagnostics with the final extraction outcome."""
    for report in reports:
        if isinstance(report, dict):
            report["recovered"] = bool(recovered)


def _pdf_bad_char_stats(text: str) -> dict:
    non_space = 0
    pua_count = 0
    replacement_count = text.count("\ufffd")
    for ch in text:
        if ch.isspace():
            continue
        non_space += 1
        code = ord(ch)
        if 0xE000 <= code <= 0xF8FF:
            pua_count += 1
    bad_count = pua_count + replacement_count
    ratio = bad_count / non_space if non_space else 0.0
    return {
        "non_space": non_space,
        "bad_chars": bad_count,
        "pua_chars": pua_count,
        "replacement_chars": replacement_count,
        "bad_ratio": round(ratio, 6),
    }


def _pdf_text_suspicious(text: str) -> Optional[dict]:
    if not text:
        return None
    stats = _pdf_bad_char_stats(text)
    if stats["bad_chars"] >= PDF_BAD_CHAR_MIN and stats["bad_ratio"] >= PDF_BAD_CHAR_RATIO:
        stats["reason"] = "bad_chars"
        return stats
    return None


def normalize_extracted_text(text: str) -> tuple[str, dict]:
    """Apply only conservative, deterministic PDF/OCR text cleanup.

    The returned diagnostics are intentionally explicit: callers can audit what
    was detected and what, if anything, was removed.
    """
    diagnostics = {
        "formfeeds": text.count("\f"),
        "watermark_lines_removed": 0,
        "page_number_lines_removed": 0,
        "header_footer_lines_removed": 0,
        "ocr_replacement_chars": text.count("\ufffd"),
        "control_chars": sum(1 for char in text if ord(char) < 32 and char not in "\n\r\t\f"),
        "soft_linebreaks_joined": 0,
        "table_fragment_lines": 0,
        "list_fragment_lines": 0,
        "leading_bom_removed": 0,
    }
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    while normalized.startswith("\ufeff"):
        normalized = normalized[1:]
        diagnostics["leading_bom_removed"] += 1
    pages = normalized.split("\f")
    boundary_counts: dict[str, int] = {}
    for page in pages:
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        for line in set(lines[:2] + lines[-2:]):
            boundary_counts[line] = boundary_counts.get(line, 0) + 1
    known_line_counts: dict[str, int] = {}
    for line in normalized.splitlines():
        stripped = line.strip()
        if stripped and KNOWN_WATERMARK_RE.search(stripped):
            known_line_counts[stripped] = known_line_counts.get(stripped, 0) + 1
    repeated_boundary = {
        line for line, count in boundary_counts.items() if count >= 2 and len(line) <= 160
    }
    kept_lines: list[str] = []
    for line in normalized.splitlines():
        stripped = line.strip()
        is_repeated_watermark = bool(
            stripped and KNOWN_WATERMARK_RE.search(stripped) and known_line_counts.get(stripped, 0) >= 2
        )
        if stripped and (is_repeated_watermark or PAGE_NUMBER_RE.fullmatch(stripped)):
            if is_repeated_watermark:
                diagnostics["watermark_lines_removed"] += 1
            else:
                diagnostics["page_number_lines_removed"] += 1
            continue
        if stripped and stripped in repeated_boundary and not stripped.endswith((".", ":", ";", "?", "!")):
            diagnostics["header_footer_lines_removed"] += 1
            continue
        if stripped.startswith(("- ", "* ", "+ ")) or re.match(r"^\d+[.)]\s+", stripped):
            diagnostics["list_fragment_lines"] += 1
        if len(re.split(r"\s{2,}", stripped)) >= 2:
            diagnostics["table_fragment_lines"] += 1
        kept_lines.append(line)
    normalized = "\n".join(kept_lines).replace("\f", "\n\n")
    before = normalized
    normalized = re.sub(r"(?<![.!?:;])\n(?=[a-zäöüß])", " ", normalized)
    diagnostics["soft_linebreaks_joined"] = max(0, before.count("\n") - normalized.count("\n"))
    normalized = re.sub(r"\n{3,}", "\n\n", normalized).strip()
    diagnostics["changed"] = normalized != text.strip()
    return normalized, diagnostics


def extract_pdf(path: Path, *, ocr_language: str = "") -> tuple[Optional[str], str, list[dict]]:
    reports: list[dict] = []
    try:
        text = _extract_pdf_pdfminer(path)
    except Exception as exc:
        reports.append(
            _error_entry(
                path,
                stage="pdfminer",
                error=f"{type(exc).__name__}: {exc}",
                fallback="pdftotext",
            )
        )
        text = None
    else:
        if text and text.strip():
            suspicious = _pdf_text_suspicious(text)
            if not suspicious:
                _finalize_pdf_reports(reports, recovered=True)
                return text, "pdfminer", reports
            reports.append(
                _error_entry(
                    path,
                    stage="pdfminer",
                    error="suspicious_text",
                    fallback="pdftotext",
                    details=suspicious,
                )
            )
        else:
            reports.append(
                _error_entry(path, stage="pdfminer", error="empty_text", fallback="pdftotext")
            )

    text, error = _extract_pdf_pdftotext(path)
    if text:
        suspicious = _pdf_text_suspicious(text)
        if not suspicious:
            _finalize_pdf_reports(reports, recovered=True)
            return text, "pdftotext", reports
        reports.append(
            _error_entry(
                path,
                stage="pdftotext",
                error="suspicious_text",
                fallback="ocr",
                details=suspicious,
            )
        )
    if error:
        reports.append(_error_entry(path, stage="pdftotext", error=error, fallback="ocr"))

    text, error = _extract_pdf_ocr(path, ocr_language=ocr_language)
    if text:
        _finalize_pdf_reports(reports, recovered=True)
        return text, "ocrmypdf", reports
    if error:
        reports.append(_error_entry(path, stage="ocrmypdf", error=error))

    _finalize_pdf_reports(reports, recovered=False)
    return None, "pdf", reports

def extract_html(path: Path) -> Optional[str]:
    from bs4 import BeautifulSoup
    html = path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return soup.get_text(separator="\n")

def extract_md(path: Path) -> Optional[str]:
    return path.read_text(encoding="utf-8", errors="replace")

def extract_ipynb(path: Path) -> Optional[str]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        nb = json.loads(raw)
    except Exception:
        stripped = raw.lstrip().lower()
        if stripped.startswith("<!doctype html") or stripped.startswith("<html"):
            return extract_html(path)
        return raw.strip() or None
    parts = []
    for cell in nb.get("cells", []):
        parts.append("".join(cell.get("source", [])))
    return "\n".join(parts)

def extract_docx(path: Path) -> Optional[str]:
    import docx
    doc = docx.Document(path)
    return "\n".join(p.text for p in doc.paragraphs)

def extract_pptx(path: Path) -> Optional[str]:
    from pptx import Presentation
    pres = Presentation(path)
    parts = []
    for slide in pres.slides:
        for shape in slide.shapes:
            if hasattr(shape, "text"):
                parts.append(shape.text)
    return "\n".join(parts)

def extract_srt(path: Path) -> Optional[str]:
    lines = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if re.match(r"^\d+$", line):
            continue
        if "-->" in line:
            continue
        lines.append(line)
    return "\n".join(lines)

def extract_vtt(path: Path) -> Optional[str]:
    lines = []
    skip_block = False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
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
        if re.match(r"^\d+$", stripped):
            continue
        if "-->" in stripped:
            continue
        lines.append(line)
    return "\n".join(lines)


def _is_binary_file(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                if b"\x00" in chunk:
                    return True
    except Exception:
        return True
    return False


def extract_text_file(path: Path) -> Optional[str]:
    if _is_binary_file(path):
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None


def _looks_like_pdf(path: Path) -> bool:
    """Detect extensionless PDFs without treating arbitrary binaries as text."""

    try:
        with path.open("rb") as handle:
            return handle.read(5) == b"%PDF-"
    except OSError:
        return False


TEXT_EXTENSIONS = {
    ".txt",
    ".text",
    ".log",
    ".rst",
    ".csv",
    ".tsv",
    ".jsonl",
    ".ndjson",
    ".xml",
}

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


def extract_code(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None

# =========================
# DISPATCH
# =========================

def extract_one(item: dict, max_chars: int, *, ocr_language: str) -> tuple[Optional[dict], list[dict]]:
    path = Path(item.get("path", ""))
    if not path.exists():
        return None, [
            {
                "path": str(path),
                "type": "extract",
                "stage": "dispatch",
                "error": "source_missing",
                "recovered": False,
            }
        ]

    ext = path.suffix.lower()
    extensionless_pdf = not ext and _looks_like_pdf(path)
    reports: list[dict] = []
    method = ""

    try:
        textual_extensions = TEXT_EXTENSIONS | set(CODE_EXTENSIONS) | {
            ".md",
            ".html",
            ".htm",
            ".ipynb",
            ".srt",
            ".vtt",
        }
        if ext in textual_extensions and _is_binary_file(path):
            reports.append(
                {
                    "path": str(path),
                    "type": "extract",
                    "stage": "integrity",
                    "error": "source_contains_nul",
                    "reason": "binary_or_corrupted_text_source",
                    "quarantined": True,
                    "recovered": False,
                }
            )
            return None, reports
        if not ext and not extensionless_pdf and _is_binary_file(path):
            reports.append(
                {
                    "path": str(path),
                    "type": "extract",
                    "stage": "integrity",
                    "error": "source_contains_nul",
                    "reason": "binary_or_corrupted_extensionless_source",
                    "quarantined": True,
                    "recovered": False,
                }
            )
            return None, reports
        if ext == ".pdf" or extensionless_pdf:
            text, method, pdf_reports = extract_pdf(path, ocr_language=ocr_language)
            reports.extend(pdf_reports)
            ftype = "pdf"
        elif ext in {".html", ".htm"}:
            text = extract_html(path)
            ftype = "html"
        elif ext == ".md":
            text = extract_md(path)
            ftype = "md"
        elif ext == ".ipynb":
            text = extract_ipynb(path)
            ftype = "ipynb"
        elif ext == ".docx":
            text = extract_docx(path)
            ftype = "docx"
        elif ext == ".pptx":
            text = extract_pptx(path)
            ftype = "pptx"
        elif ext == ".srt":
            text = extract_srt(path)
            ftype = "srt"
        elif ext == ".vtt":
            text = extract_vtt(path)
            ftype = "vtt"
        elif ext in TEXT_EXTENSIONS:
            text = extract_text_file(path)
            ftype = "text"
        elif ext in CODE_EXTENSIONS:
            text = extract_code(path)
            ftype = "code"
        elif not ext:
            # User-curated source collections often contain a deliberately
            # extensionless plain-text export.  Accept it only after the
            # binary/NUL check above; files with an actual unknown suffix
            # remain explicit extraction failures.
            text = extract_text_file(path)
            ftype = "text"
        else:
            reports.append(
                {
                    "path": str(path),
                    "type": "extract",
                    "stage": "dispatch",
                    "error": f"unsupported_extension:{ext or '<none>'}",
                    "recovered": False,
                }
            )
            return None, reports

        if not text:
            reports.append(
                {
                    "path": str(path),
                    "type": "extract",
                    "stage": "extract_one",
                    "error": "empty_text",
                    "recovered": False,
                }
            )
            return None, reports

        raw_extracted_text = text
        raw_extracted_sha256 = hashlib.sha256(raw_extracted_text.encode("utf-8")).hexdigest()
        text, normalization_report = normalize_extracted_text(raw_extracted_text)
        if normalization_report.get("ocr_replacement_chars", 0):
            reports.append(
                {
                    "path": str(path),
                    "type": "extract",
                    "stage": "integrity",
                    "error": "source_replacement_char",
                    "reason": "invalid_utf8_was_replaced",
                    "quarantined": True,
                    "recovered": False,
                }
            )
            return None, reports
        if not text:
            reports.append(
                {
                    "path": str(path),
                    "type": "extract",
                    "stage": "normalize",
                    "error": "empty_text_after_normalization",
                    "recovered": False,
                }
            )
            return None, reports

        source_bytes = path.read_bytes()
        source_sha256 = hashlib.sha256(source_bytes).hexdigest()
        payload = {
            "name": item.get("name"),
            "path": str(path),
            "source_path": str(path),
            "source_file": path.name,
            "source_sha256": source_sha256,
            "type": ftype,
            "text": text,
            "extraction_method": method or f"{ftype}_local",
            "raw_extracted_sha256": raw_extracted_sha256,
            "normalization_report": normalization_report,
        }
        if ftype == "pdf" and method:
            payload["extraction_method"] = method
        if ftype == "code":
            payload["language"] = CODE_EXTENSIONS.get(ext, "unknown")
        return payload, reports

    except Exception as exc:
        reports.append(
            {
                "path": str(path),
                "type": "extract",
                "stage": "extract_one",
                "error": f"{type(exc).__name__}: {exc}",
                "recovered": False,
            }
        )
        return None, reports


def _extract_worker(payload: tuple[dict, int, str]) -> tuple[Optional[dict], list[dict]]:
    item, max_chars, ocr_language = payload
    return extract_one(item, max_chars, ocr_language=ocr_language)

# =========================
# MAIN
# =========================

def _safe_output_name(value: str) -> str:
    raw = value or "source"
    stem = Path(raw).stem or raw
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_"}) else "_" for ch in stem).strip("_")
    if not safe:
        safe = "source"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{safe}_{digest}.jsonl"


def _split_text(text: str, max_chars: int) -> list[str]:
    return [chunk["text"].strip() for chunk in semantic_chunks(text, max_chars) if chunk["text"].strip()] or [text]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract text from training candidates")
    parser.add_argument("--input", default="train_candidates.jsonl", help="Input JSONL file")
    parser.add_argument("--output", default="extracted_text.jsonl", help="Output JSONL file")
    parser.add_argument(
        "--output-mode",
        choices=["single", "per-file"],
        default="single",
        help="Output mode: single JSONL or per-file JSONL",
    )
    parser.add_argument(
        "--output-dir",
        default="",
        help="Directory for per-file output (default: <output>/extracted_text)",
    )
    parser.add_argument("--max-chars", type=int, default=10_000, help="Max chars per record")
    parser.add_argument("--workers", type=int, default=4, help="Process workers")
    parser.add_argument(
        "--error-report",
        default="",
        help="Optional JSONL report for per-file extraction errors.",
    )
    parser.add_argument(
        "--ocr-lang",
        default="",
        help="OCR language(s) for PDF fallback (ocrmypdf).",
    )
    return parser.parse_args()


def main() -> None:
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
            output_dir = output_path.parent / "extracted_text"
        output_dir.mkdir(parents=True, exist_ok=True)

    def _iter_items() -> list[dict]:
        with input_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield _json_loads(line)
                except Exception:
                    continue

    print("Items to extract: streaming")

    out_handle = None
    if output_mode == "single":
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out_handle = output_path.open("w", encoding="utf-8")

    error_handle = None
    diagnostic_count = 0
    recovered_count = 0
    failure_count = 0
    error_report_path = Path(args.error_report).expanduser() if args.error_report else None
    if error_report_path:
        error_report_path.parent.mkdir(parents=True, exist_ok=True)
        error_handle = error_report_path.open("w", encoding="utf-8")

    submitted = [0]
    opened = set()

    def _payloads():
        for item in _iter_items():
            submitted[0] += 1
            yield (item, args.max_chars, args.ocr_lang)

    chunksize = 20
    workers = max(1, args.workers)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for result, reports in pool.map(_extract_worker, _payloads(), chunksize=chunksize):
            if error_handle and reports:
                for report in reports:
                    error_handle.write(_json_dumps(report) + "\n")
                    diagnostic_count += 1
                    if report.get("recovered") is True:
                        recovered_count += 1
                    else:
                        failure_count += 1
            if not result:
                continue
            text = result.get("text") or ""
            if not isinstance(text, str) or not text.strip():
                continue
            chunks = [chunk for chunk in semantic_chunks(text, args.max_chars) if chunk["text"].strip()]
            total_chunks = len(chunks)
            source_key = result.get("path") or result.get("name") or "source"
            out_path = None
            if output_mode == "per-file" and output_dir:
                out_path = output_dir / _safe_output_name(str(source_key))
            if output_mode == "per-file" and out_path:
                out_key = str(out_path)
                mode = "a" if out_key in opened else "w"
                opened.add(out_key)
                with out_path.open(mode, encoding="utf-8") as handle:
                    for index, chunk in enumerate(chunks, start=1):
                        payload = dict(result)
                        payload["text"] = chunk["text"].strip()
                        payload["chunk_index"] = index
                        payload["chunk_count"] = total_chunks
                        payload["chunk_total"] = total_chunks
                        payload["char_start"] = chunk["char_start"]
                        payload["char_end"] = chunk["char_end"]
                        payload["repair_status"] = "extracted"
                        payload["source_path"] = str(source_key)
                        line = _json_dumps(payload)
                        handle.write(line + "\n")
            else:
                for index, chunk in enumerate(chunks, start=1):
                    payload = dict(result)
                    payload["text"] = chunk["text"].strip()
                    payload["chunk_index"] = index
                    payload["chunk_count"] = total_chunks
                    payload["chunk_total"] = total_chunks
                    payload["char_start"] = chunk["char_start"]
                    payload["char_end"] = chunk["char_end"]
                    payload["repair_status"] = "extracted"
                    payload["source_path"] = str(source_key)
                    line = _json_dumps(payload)
                    out_handle.write(line + "\n")

    if out_handle:
        out_handle.close()
    if error_handle:
        error_handle.close()
    if output_mode == "per-file" and output_dir:
        print(f"Output dir: {output_dir.resolve()}")
    else:
        print(f"Output file: {output_path.resolve()}")
    if error_report_path:
        print(
            f"Extraction diagnostics: {error_report_path.resolve()} "
            f"({diagnostic_count} entries; {recovered_count} recovered, "
            f"{failure_count} failures)"
        )
    print(f"Items processed: {submitted[0]}")
    print("Extraction done.")

if __name__ == "__main__":
    main()
