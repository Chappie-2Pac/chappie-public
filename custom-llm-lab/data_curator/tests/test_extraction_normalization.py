import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from extract_content import extract_one, extract_pdf, normalize_extracted_text


def test_normalization_reports_safe_pdf_and_ocr_artifacts():
    raw = (
        "Course Header\n1\nUseful soft\nline\n- list item\n\n"
        "Course Header\n2\nEnrichmentors\nUseful facts.\n"
        "Enrichmentors\nTable  value  42\nBad �\f"
    )
    normalized, report = normalize_extracted_text(raw)

    assert "Useful soft line" in normalized
    assert "Enrichmentors" not in normalized
    assert "Useful facts." in normalized
    assert report["formfeeds"] == 1
    assert report["page_number_lines_removed"] == 2
    assert report["watermark_lines_removed"] == 2
    assert report["soft_linebreaks_joined"] >= 1
    assert report["ocr_replacement_chars"] == 1
    assert report["list_fragment_lines"] == 1
    assert report["table_fragment_lines"] >= 1


def test_normalization_removes_only_leading_bom():
    normalized, report = normalize_extracted_text("\ufeff\ufeffUseful fact.\nEmbedded\ufeffmarker")

    assert normalized.startswith("Useful fact.")
    assert normalized.endswith("Embedded\ufeffmarker")
    assert report["leading_bom_removed"] == 2


def test_text_source_with_nul_is_quarantined_even_after_first_block(tmp_path):
    source = tmp_path / "corrupt.txt"
    source.write_bytes(b"A" * 4096 + b"\x00" + b"B" * 64)

    payload, reports = extract_one({"path": str(source)}, 100, ocr_language="")

    assert payload is None
    assert reports[0]["error"] == "source_contains_nul"
    assert reports[0]["quarantined"] is True


def test_text_source_with_invalid_utf8_is_quarantined(tmp_path):
    source = tmp_path / "invalid.txt"
    source.write_bytes((b"A useful source fact is retained. " * 20) + b"\xff")

    payload, reports = extract_one({"path": str(source)}, 100, ocr_language="")

    assert payload is None
    assert any(report["error"] == "source_replacement_char" for report in reports)
    assert any(report["quarantined"] is True for report in reports)


def test_single_watermark_is_preserved_to_avoid_false_removal():
    normalized, report = normalize_extracted_text("Enrichmentors\nA useful fact.")
    assert "Enrichmentors" in normalized
    assert report["watermark_lines_removed"] == 0


def test_pdf_fallback_diagnostics_are_marked_recovered(monkeypatch, tmp_path):
    source = tmp_path / "fallback.pdf"
    source.write_bytes(b"pdf fixture")
    monkeypatch.setattr(
        "extract_content._extract_pdf_pdfminer",
        lambda _path: "bad \ue000\ue001\ue002 text",
    )
    monkeypatch.setattr(
        "extract_content._extract_pdf_pdftotext",
        lambda _path: (None, "pdftotext_empty"),
    )
    monkeypatch.setattr(
        "extract_content._extract_pdf_ocr",
        lambda _path, ocr_language: ("Recovered OCR text.", None),
    )

    text, method, reports = extract_pdf(source, ocr_language="eng")

    assert text == "Recovered OCR text."
    assert method == "ocrmypdf"
    assert reports
    assert all(report["recovered"] is True for report in reports)


def test_pdf_exhausted_fallback_is_an_unrecovered_failure(monkeypatch, tmp_path):
    source = tmp_path / "broken.pdf"
    source.write_bytes(b"pdf fixture")
    monkeypatch.setattr("extract_content._extract_pdf_pdfminer", lambda _path: "")
    monkeypatch.setattr(
        "extract_content._extract_pdf_pdftotext",
        lambda _path: (None, "pdftotext_empty"),
    )
    monkeypatch.setattr(
        "extract_content._extract_pdf_ocr",
        lambda _path, ocr_language: (None, "ocrmypdf_not_available"),
    )

    text, method, reports = extract_pdf(source, ocr_language="eng")

    assert text is None
    assert method == "pdf"
    assert reports
    assert all(report["recovered"] is False for report in reports)


def test_unsupported_source_is_reported_instead_of_silently_dropped(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"unsupported")

    payload, reports = extract_one({"path": str(source)}, 100, ocr_language="")

    assert payload is None
    assert reports[0]["error"].startswith("unsupported_extension:")
    assert reports[0]["recovered"] is False


def test_extensionless_utf8_source_is_extracted_as_text(tmp_path):
    source = tmp_path / "curated-source"
    source.write_text("A useful extensionless source fact.\n", encoding="utf-8")

    payload, reports = extract_one({"path": str(source), "name": source.name}, 100, ocr_language="")

    assert reports == []
    assert payload is not None
    assert payload["type"] == "text"
    assert payload["text"] == "A useful extensionless source fact."


def test_extensionless_pdf_is_extracted_by_magic_header(monkeypatch, tmp_path):
    source = tmp_path / "curated-pdf"
    source.write_bytes(b"%PDF-1.7\nnot a complete fixture")
    monkeypatch.setattr(
        "extract_content.extract_pdf",
        lambda _path, ocr_language: ("A useful PDF fact.", "pdfminer", []),
    )

    payload, reports = extract_one({"path": str(source), "name": source.name}, 100, ocr_language="eng")

    assert reports == []
    assert payload is not None
    assert payload["type"] == "pdf"
    assert payload["text"] == "A useful PDF fact."


def test_extensionless_binary_source_is_quarantined(tmp_path):
    source = tmp_path / "binary-source"
    source.write_bytes(b"binary prefix\x00binary payload")

    payload, reports = extract_one({"path": str(source), "name": source.name}, 100, ocr_language="")

    assert payload is None
    assert reports[0]["error"] == "source_contains_nul"
    assert reports[0]["quarantined"] is True
