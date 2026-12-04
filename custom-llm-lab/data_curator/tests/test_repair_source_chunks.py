import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from repair_source_chunks import repair, semantic_chunks


def test_semantic_chunks_preserve_text_and_respect_limit():
    text = "First sentence with facts.\n\nSecond paragraph with more facts. " * 80
    chunks = semantic_chunks(text, max_chars=256, overlap_chars=20)
    assert chunks
    assert all(len(chunk["text"]) <= 256 for chunk in chunks)
    normalized = " ".join(" ".join(chunk["text"].split()) for chunk in chunks)
    assert "First sentence with facts." in normalized
    assert "Second paragraph with more facts." in normalized


def test_source_repair_rechunks_only_text_chunks_and_removes_known_watermark(tmp_path):
    source_root = tmp_path / "sources"
    source_root.mkdir()
    source = source_root / "lesson.txt"
    source.write_text(
        "Enrichmentors\nGrowing through Excellence over 40 years to become Best in Management\n\f"
        + "Useful section heading.\n\n"
        + "A source sentence with important facts. " * 100
        + "\nEnrichmentors\nGrowing through Excellence over 40 years to become Best in Management\n",
        encoding="utf-8",
    )
    input_path = tmp_path / "input.jsonl"
    input_path.write_text(
        "\n".join(
            [
                json.dumps({"id": "raw-1", "type": "text_chunk", "topic": "lesson.txt", "text": "old chunk"}),
                json.dumps({"id": "curated-1", "type": "curated", "topic": "Lesson", "text": "Keep me"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    output_path = tmp_path / "output.jsonl"
    report_path = tmp_path / "report.json"

    report = repair(input_path, output_path, report_path, source_root, 256, 20)
    rows = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines()]
    rebuilt = [row for row in rows if row.get("repair_status") == "source_rechunked"]
    passthrough = [row for row in rows if row.get("id") == "curated-1"]

    assert report["counts"]["rebuilt_sources"] == 1
    assert rebuilt
    assert passthrough == [{"id": "curated-1", "type": "curated", "topic": "Lesson", "text": "Keep me"}]
    assert all("Enrichmentors" not in row["text"] for row in rebuilt)
    assert all("char_start" in row and "char_end" in row for row in rebuilt)
    assert all("source_sha256" in row and row["chunk_total"] == len(rebuilt) for row in rebuilt)
