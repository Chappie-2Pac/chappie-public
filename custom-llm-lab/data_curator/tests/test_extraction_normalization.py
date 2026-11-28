import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from extract_content import normalize_extracted_text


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


def test_single_watermark_is_preserved_to_avoid_false_removal():
    normalized, report = normalize_extracted_text("Enrichmentors\nA useful fact.")
    assert "Enrichmentors" in normalized
    assert report["watermark_lines_removed"] == 0
