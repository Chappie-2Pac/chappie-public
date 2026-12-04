import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from semantic_chunker import semantic_chunks
from extract_content import extract_one


def _normalise(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def test_semantic_chunks_are_bounded_indexed_and_lossless():
    text = "# Heading\n\n" + " ".join(
        f"Sentence {index} contains a complete fact." for index in range(80)
    )
    chunks = semantic_chunks(text, max_chars=240, overlap_chars=24)

    assert chunks
    assert all(len(item["text"]) <= 240 for item in chunks)
    assert [item["chunk_index"] for item in chunks] == list(range(1, len(chunks) + 1))
    assert all(item["chunk_total"] == len(chunks) for item in chunks)
    assert _normalise(" ".join(item["text"] for item in chunks)).find("Sentence 0") >= 0
    # The non-overlap source coverage is contiguous; overlap may duplicate text
    # but must never create a gap.
    assert chunks[0]["char_start"] == 0
    for previous, current in zip(chunks, chunks[1:]):
        assert current["char_start"] <= previous["char_end"]
    cursor = 0
    covered_parts = []
    for item in chunks:
        start = max(cursor, item["char_start"])
        covered_parts.append(text[start : item["char_end"]])
        cursor = item["char_end"]
    assert _normalise("".join(covered_parts)) == _normalise(text)


def test_semantic_chunks_are_idempotent_and_reject_invalid_configuration():
    text = "A short paragraph.\n\nAnother short paragraph. " * 20
    assert semantic_chunks(text, 180, 20) == semantic_chunks(text, 180, 20)
    with pytest.raises(ValueError):
        semantic_chunks(text, 0)
    with pytest.raises(ValueError):
        semantic_chunks(text, 100, -1)


def test_hard_cut_before_punctuation_is_not_claimed_safe():
    text = "x" * 20 + ". The next sentence continues with source facts."
    chunks = semantic_chunks(text, max_chars=20, overlap_chars=0)
    assert chunks[0]["char_end"] == 20
    assert chunks[0]["text"] == "x" * 20
    assert chunks[0]["start_boundary_safe"] is True
    assert chunks[0]["end_boundary_safe"] is False
    assert chunks[0]["boundary_safe"] is False
    assert chunks[-1]["end_boundary_safe"] is True
    assert chunks[-1]["start_boundary_safe"] is False
    assert chunks[-1]["boundary_safe"] is False


def test_overlap_window_exposes_unsafe_start_boundary():
    text = "First sentence contains enough facts for a teaching unit. " * 20
    chunks = semantic_chunks(text, max_chars=180, overlap_chars=40)
    assert len(chunks) > 1
    assert chunks[0]["start_boundary_safe"] is True
    assert any(item["start_boundary_safe"] is False for item in chunks[1:])
    assert any(item["boundary_safe"] is False for item in chunks[1:])


def test_long_corruption_gap_does_not_create_sliding_mini_chunks():
    text = "Introductory facts.\n\n" + "\x00" * 5000 + "\n\nThe final fact is retained."

    chunks = semantic_chunks(text, max_chars=900, overlap_chars=120, min_chunk_chars=120)

    assert chunks
    assert all(len(item["text"]) <= 900 for item in chunks)
    assert all(len(item["text"]) >= 120 for item in chunks[:-1])
    assert all(
        current["char_start"] > previous["char_start"]
        for previous, current in zip(chunks, chunks[1:])
    )
    assert max(item["char_end"] - item["char_start"] for item in chunks[:-1]) >= 800


def test_extraction_records_complete_provenance(tmp_path):
    source = tmp_path / "lesson.txt"
    source.write_text("A source sentence. " * 40, encoding="utf-8")
    payload, reports = extract_one({"path": str(source), "name": source.name}, 120, ocr_language="")

    assert not reports
    assert payload["source_path"] == str(source)
    assert payload["source_file"] == source.name
    assert len(payload["source_sha256"]) == 64
    assert payload["extraction_method"] == "text_local"
