import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from export_training_ready_units import repair_export_record, route_record


def test_export_routes_only_traceable_records_to_accepted():
    accepted, accepted_flags = route_record(
        {
            "text": "A useful source fact.",
            "source_path": "lesson.txt",
            "source_file": "lesson.txt",
            "source_sha256": "a" * 64,
            "extraction_method": "text_local",
        }
    )
    review, review_flags = route_record({"text": "Keep this for review."})
    rejected, rejected_flags = route_record({"text": ""})

    assert accepted == "accepted"
    assert accepted_flags == []
    assert review == "review"
    assert "review_missing_source_path" in review_flags
    assert rejected == "rejected"
    assert rejected_flags == ["rejected_empty_or_invalid_text"]


def test_export_repairs_only_source_confirmed_artifacts(tmp_path):
    source = tmp_path / "lesson.txt"
    watermark = "Enrichmentors\nGrowing through Excellence"
    source.write_text(watermark + "\nUseful fact.\f" + watermark, encoding="utf-8")
    record = {
        "text": watermark + "\nUseful fact.\f" + watermark,
        "source_path": str(source),
        "source_file": source.name,
        "source_sha256": "a" * 64,
        "extraction_method": "jsonl_import",
    }
    repaired = repair_export_record(record)
    assert repaired["repair_status"] == "source_artifacts_normalized"
    assert "Enrichmentors" not in repaired["text"]
    assert "\f" not in repaired["text"]
    assert "Useful fact." in repaired["text"]
    assert record["text"].count("\f") == 1


def test_export_marks_cross_language_sources_without_unsubstantiated_flag(tmp_path):
    source = tmp_path / "persian.txt"
    source.write_text("این یک منبع فارسی درباره مدل زبانی است.", encoding="utf-8")
    status, flags = route_record(
        {
            "text": "A language model generates text from input.",
            "source_path": str(source),
            "source_file": source.name,
            "source_sha256": "a" * 64,
            "extraction_method": "text_local",
        }
    )
    assert status == "review"
    assert "review_cross_language_source" in flags
    assert "review_unsubstantiated" not in flags
    assert "review_source_overlap" not in flags


def test_export_classifies_noisy_transcripts_separately(tmp_path):
    source = tmp_path / "transcript.txt"
    source.write_text(
        "\n".join(["Okay.", "And then.", "Now.", "It works."] * 8),
        encoding="utf-8",
    )
    status, flags = route_record(
        {
            "text": "A coherent summary of the demonstrated procedure.",
            "source_path": str(source),
            "source_file": source.name,
            "source_sha256": "a" * 64,
            "extraction_method": "speech_transcription",
        }
    )
    assert status == "review"
    assert "review_source_transcription_noise" in flags
    assert "review_unsubstantiated" not in flags
