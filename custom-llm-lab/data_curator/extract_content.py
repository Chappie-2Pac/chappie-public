#!/usr/bin/env python3
"""
extract_contents.py

Extracts text from training candidate files
"""

import json
import re
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from typing import Optional

# =========================
# CONFIG
# =========================

IN_FILE = Path("train_candidates.jsonl")
OUT_FILE = Path("extracted_text.jsonl")

MAX_CHARS = 200_000
WORKERS = 4

# =========================
# EXTRACTORS
# =========================

def extract_pdf(path: Path) -> Optional[str]:
    from pdfminer.high_level import extract_text
    return extract_text(path)

def extract_html(path: Path) -> Optional[str]:
    from bs4 import BeautifulSoup
    html = path.read_text(errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return soup.get_text(separator="\n")

def extract_md(path: Path) -> Optional[str]:
    return path.read_text(errors="ignore")

def extract_ipynb(path: Path) -> Optional[str]:
    nb = json.loads(path.read_text(errors="ignore"))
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
    for line in path.read_text(errors="ignore").splitlines():
        if re.match(r"^\d+$", line):
            continue
        if "-->" in line:
            continue
        lines.append(line)
    return "\n".join(lines)

# =========================
# DISPATCH
# =========================

def extract_one(item: dict) -> Optional[dict]:
    path = Path(item.get("path", ""))
    if not path.exists():
        return None

    ext = path.suffix.lower()

    try:
        if ext == ".pdf":
            text = extract_pdf(path)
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
        else:
            return None

        if not text:
            return None

        text = text.strip()
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS]

        return {
            "name": item.get("name"),
            "path": str(path),
            "type": ftype,
            "text": text,
        }

    except Exception:
        return None

# =========================
# MAIN
# =========================

def main():
    items = [json.loads(l) for l in IN_FILE.read_text().splitlines()]
    print(f"Items to extract: {len(items)}")

    with OUT_FILE.open("w", encoding="utf-8") as out, \
         ProcessPoolExecutor(max_workers=WORKERS) as pool:

        for result in pool.map(extract_one, items):
            if not result:
                continue
            out.write(json.dumps(result, ensure_ascii=False) + "\n")

    print("Extraction done.")

if __name__ == "__main__":
    main()
