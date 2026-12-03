import hashlib
import json
import sys
from collections import Counter
from uuid import NAMESPACE_URL, uuid5
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from export_training_ready_units import main as export_main
from export_training_ready_units import _source_coverage, repair_export_record, route_record
import ingest_teaching_units_jsonl as ingest_units
try:
    import teaching_unit_extractor
    from teaching_unit_extractor import _provenance_from_extracted_item, _source_key
except ImportError:  # public release intentionally omits the Ollama legacy module
    teaching_unit_extractor = None
    _provenance_from_extracted_item = None
    _source_key = None


LEGACY_EXTRACTOR = pytest.mark.skipif(
    teaching_unit_extractor is None,
    reason="historical Ollama extractor is not shipped in the public release",
)


def test_export_routes_only_traceable_records_to_accepted(tmp_path):
    source = tmp_path / "lesson.txt"
    source.write_text("A useful source fact.", encoding="utf-8")
    accepted, accepted_flags = route_record(
        {
            "text": "A useful source fact.",
            "decision": "keep",
            "source_path": str(source),
            "source_file": source.name,
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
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


def test_operator_curated_source_set_can_replace_missing_unit_decision(tmp_path):
    source = tmp_path / "lesson.txt"
    source.write_text("A useful source fact.", encoding="utf-8")
    status, flags = route_record(
        {
            "text": "A useful source fact.",
            "source_path": str(source),
            "source_file": source.name,
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "extraction_method": "text_local",
        },
        operator_curated=True,
    )

    assert status == "accepted"
    assert flags == []


def test_operator_curated_source_set_does_not_bypass_deterministic_flags(tmp_path):
    source = tmp_path / "lesson.txt"
    source.write_text("A useful source fact.", encoding="utf-8")
    status, flags = route_record(
        {
            "text": "A useful source fact.",
            "source_path": str(tmp_path / "missing.txt"),
            "source_file": source.name,
            "source_sha256": "a" * 64,
            "extraction_method": "text_local",
        },
        operator_curated=True,
    )

    assert status == "review"
    assert "review_source_unavailable" in flags


def test_export_never_accepts_a_missing_source_path():
    status, flags = route_record(
        {
            "text": "A source-backed statement.",
            "decision": "keep",
            "source_path": "/definitely/missing/lesson.txt",
            "source_file": "lesson.txt",
            "source_sha256": "a" * 64,
            "extraction_method": "text_local",
        }
    )

    assert status == "review"
    assert "review_source_unavailable" in flags


def test_source_coverage_distinguishes_ingested_but_unreviewed_sources(tmp_path):
    source_root = tmp_path / "extracted_outputs"
    source_root.mkdir()
    (source_root / "reviewed.txt").write_text("reviewed", encoding="utf-8")
    (source_root / "pending.txt").write_text("pending", encoding="utf-8")

    report = _source_coverage(
        source_root=source_root,
        database_sources={"reviewed.txt": 2, "pending.txt": 1},
        output_sources={
            "reviewed.txt": Counter({"accepted": 1, "review": 1}),
        },
    )

    assert report["inventory_sources"] == 2
    assert report["ingested_sources"] == 2
    assert report["export_reviewed_sources"] == 1
    assert report["fully_processed"] is False
    assert report["status_counts"]["accepted_and_review"] == 1
    assert report["status_counts"]["ingested_without_review_decision"] == 1
    assert report["unreviewed_source_examples"] == ["pending.txt"]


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


def test_export_routes_unreviewed_and_course_meta_units_out_of_accepted():
    status, flags = route_record(
        {
            "text": "Thank you for enrolling in this course.",
            "source_path": "lesson.txt",
            "source_file": "lesson.txt",
            "source_sha256": "a" * 64,
            "extraction_method": "text_local",
        }
    )
    assert status == "review"
    assert "review_missing_decision" in flags
    assert "review_course_meta" in flags

    status, flags = route_record(
        {
            "text": "A source fact.",
            "decision": "drop",
            "source_path": "lesson.txt",
            "source_file": "lesson.txt",
            "source_sha256": "a" * 64,
            "extraction_method": "text_local",
        }
    )
    assert status == "rejected"
    assert flags == ["rejected_review_decision"]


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


@LEGACY_EXTRACTOR
def test_teaching_unit_extractor_carries_extraction_provenance(tmp_path):
    source = tmp_path / "lesson.txt"
    source.write_text("A local source.", encoding="utf-8")
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()

    provenance = _provenance_from_extracted_item(
        {
            "name": source.name,
            "source_file": source.name,
            "source_sha256": source_hash,
            "extraction_method": "speech_transcription",
        },
        str(source),
    )

    assert provenance["source_file"] == source.name
    assert provenance["source_path"] == str(source)
    assert provenance["source_sha256"] == source_hash
    assert provenance["extraction_method"] == "speech_transcription"
    assert provenance["unit_id"].startswith("unit_")
    assert provenance["source_id"].startswith("src_")
    assert provenance["provenance_version"] == 1
    assert provenance["citation"].startswith(source.name)
    assert provenance["source_locator"]["kind"] == "source_chunk"


@LEGACY_EXTRACTOR
def test_teaching_resume_key_distinguishes_legacy_chunks_without_indices():
    first = _source_key("lesson.md", None, text="first chunk")
    second = _source_key("lesson.md", None, text="second chunk")

    assert first != second


@LEGACY_EXTRACTOR
def test_source_key_tolerates_malformed_chunk_indices():
    first = _source_key(
        "lesson.md",
        "legacy-a",
        source_chunk_index="legacy-source-a",
        text="same content",
    )
    second = _source_key(
        "lesson.md",
        "legacy-b",
        source_chunk_index="legacy-source-b",
        text="same content",
    )

    assert first != second
    assert "legacy-a" not in first
    assert "legacy-source-a" not in first


@LEGACY_EXTRACTOR
def test_teaching_unit_extractor_main_writes_provenance(tmp_path, monkeypatch):
    source = tmp_path / "lesson.txt"
    source.write_text("source text " * 60, encoding="utf-8")
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    input_path = tmp_path / "extracted_text.jsonl"
    output_path = tmp_path / "teaching_units.jsonl"
    input_path.write_text(
        json.dumps(
            {
                "path": str(source),
                "name": source.name,
                "text": "source text " * 60,
                "source_sha256": source_hash,
                "extraction_method": "text_local",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(teaching_unit_extractor, "INPUT_FILE", input_path)
    monkeypatch.setattr(teaching_unit_extractor, "OUTPUT_FILE", output_path)
    monkeypatch.setattr(teaching_unit_extractor, "guard_url", lambda url, **_: url)
    monkeypatch.setattr(
        teaching_unit_extractor,
        "call_ollama",
        lambda _prompt: json.dumps(
            [
                {
                    "type": "Concept",
                    "topic": "Provenance",
                    "core_idea": "Preserve provenance.",
                    "why_it_matters": "Traceability supports review.",
                    "key_points": ["Keep the source hash."],
                }
            ]
        ),
    )
    monkeypatch.setattr(teaching_unit_extractor.time, "sleep", lambda _seconds: None)

    teaching_unit_extractor.main([])
    record = json.loads(output_path.read_text(encoding="utf-8").splitlines()[0])
    assert record["source_sha256"] == source_hash
    assert record["extraction_method"] == "text_local"


@LEGACY_EXTRACTOR
def test_teaching_unit_extractor_derives_provenance_from_chunk_directory(tmp_path, monkeypatch):
    source = tmp_path / "lesson.txt"
    source.write_text("source text " * 60, encoding="utf-8")
    input_dir = tmp_path / "dedup_chunks"
    input_dir.mkdir()
    (input_dir / "chunk.jsonl").write_text(
        json.dumps(
            {
                "source_path": str(source),
                "text": "source text " * 60,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    output_path = tmp_path / "teaching_units.jsonl"
    monkeypatch.setattr(teaching_unit_extractor, "guard_url", lambda url, **_: url)
    monkeypatch.setattr(
        teaching_unit_extractor,
        "call_ollama",
        lambda _prompt: json.dumps(
            [
                {
                    "type": "Concept",
                    "topic": "Provenance",
                    "core_idea": "Derive provenance.",
                    "why_it_matters": "Traceability supports review.",
                    "key_points": ["Derive a stable source hash."],
                }
            ]
        ),
    )
    monkeypatch.setattr(teaching_unit_extractor.time, "sleep", lambda _seconds: None)

    teaching_unit_extractor.main(
        ["--input", str(input_dir), "--output", str(output_path)]
    )
    record = json.loads(output_path.read_text(encoding="utf-8").splitlines()[0])

    assert record["source_file"] == source.name
    assert record["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert record["extraction_method"] == "jsonl_chunk"


def test_full_export_recomputes_missing_source_hash(tmp_path, monkeypatch):
    import duckdb

    source = tmp_path / "lesson.txt"
    source.write_text(
        "A local source explains deterministic pipeline export and provenance fields.",
        encoding="utf-8",
    )
    db_path = tmp_path / "data_curator.db"
    con = duckdb.connect(str(db_path))
    con.execute(
        "CREATE TABLE teaching_units (unit_id VARCHAR, source_file VARCHAR, unit_type VARCHAR, topic VARCHAR, content JSON)"
    )
    con.execute(
        "CREATE TABLE teaching_unit_reviews (unit_id VARCHAR, decision VARCHAR, quality DOUBLE, engineering_value DOUBLE, notes VARCHAR)"
    )
    con.execute("CREATE TABLE files (file_id VARCHAR, path VARCHAR, filename VARCHAR, sha256 VARCHAR)")
    content = {
        "text": "A local source explains deterministic pipeline export and provenance fields.",
        "source_path": str(source),
        "source_file": source.name,
        "extraction_method": "text_local",
    }
    con.execute(
        "INSERT INTO teaching_units VALUES (?, ?, ?, ?, ?)",
        ["unit-1", None, "curated", "Pipeline", json.dumps(content)],
    )
    con.execute(
        "INSERT INTO teaching_unit_reviews VALUES (?, ?, ?, ?, ?)",
        ["unit-1", "keep", 0.9, 0.9, "reviewed"],
    )
    con.close()

    prefix = tmp_path / "training_ready_units"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "export_training_ready_units.py",
            "--db",
            str(db_path),
            "--output-prefix",
            str(prefix),
        ],
    )
    export_main()

    rows = [
        json.loads(line)
        for line in (tmp_path / "training_ready_units.accepted.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert len(rows) == 1
    assert rows[0]["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert rows[0]["extraction_method"] == "text_local"


def test_full_export_uses_only_latest_review_decision(tmp_path, monkeypatch):
    import duckdb

    source = tmp_path / "lesson.txt"
    source.write_text("A source-backed pipeline fact.", encoding="utf-8")
    db_path = tmp_path / "data_curator.db"
    con = duckdb.connect(str(db_path))
    con.execute(
        "CREATE TABLE teaching_units (unit_id VARCHAR, source_file VARCHAR, unit_type VARCHAR, topic VARCHAR, content JSON)"
    )
    con.execute(
        """
        CREATE TABLE teaching_unit_reviews (
            review_id VARCHAR, unit_id VARCHAR, decision VARCHAR,
            quality DOUBLE, engineering_value DOUBLE, notes VARCHAR,
            created_at TIMESTAMP
        )
        """
    )
    con.execute("CREATE TABLE files (file_id VARCHAR, path VARCHAR, filename VARCHAR, sha256 VARCHAR)")
    content = {
        "text": "A source-backed pipeline fact.",
        "source_path": str(source),
        "source_file": source.name,
        "extraction_method": "text_local",
    }
    con.execute(
        "INSERT INTO teaching_units VALUES (?, ?, ?, ?, ?)",
        ["unit-history", None, "reviewed", "Pipeline", json.dumps(content)],
    )
    con.executemany(
        "INSERT INTO teaching_unit_reviews VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ["review-old", "unit-history", "keep", 0.9, 0.9, "old", "2025-01-01"],
            ["review-new", "unit-history", "drop", 0.9, 0.9, "new", "2025-01-02"],
        ],
    )
    con.close()

    prefix = tmp_path / "history_export"
    monkeypatch.setattr(
        sys,
        "argv",
        ["export_training_ready_units.py", "--db", str(db_path), "--output-prefix", str(prefix)],
    )
    export_main()

    report = json.loads(
        (tmp_path / "history_export.quality-report.json").read_text(encoding="utf-8")
    )
    assert report["selected_units"] == 0
    assert (tmp_path / "history_export.accepted.jsonl").read_text(encoding="utf-8") == ""


def test_full_export_routes_exact_duplicate_texts_to_review(tmp_path, monkeypatch):
    import duckdb

    sources = []
    for name in ("lesson_a.txt", "lesson_b.txt"):
        source = tmp_path / name
        source.write_text("The same source-backed fact.", encoding="utf-8")
        sources.append(source)
    db_path = tmp_path / "data_curator.db"
    con = duckdb.connect(str(db_path))
    con.execute(
        "CREATE TABLE teaching_units (unit_id VARCHAR, source_file VARCHAR, unit_type VARCHAR, topic VARCHAR, content JSON)"
    )
    con.execute(
        """
        CREATE TABLE teaching_unit_reviews (
            review_id VARCHAR, unit_id VARCHAR, decision VARCHAR,
            quality DOUBLE, engineering_value DOUBLE, notes VARCHAR,
            created_at TIMESTAMP
        )
        """
    )
    con.execute("CREATE TABLE files (file_id VARCHAR, path VARCHAR, filename VARCHAR, sha256 VARCHAR)")
    for index, source in enumerate(sources, start=1):
        content = {
            "text": "The same source-backed fact.",
            "source_path": str(source),
            "source_file": source.name,
            "extraction_method": "text_local",
        }
        unit_id = f"unit-duplicate-{index}"
        con.execute(
            "INSERT INTO teaching_units VALUES (?, ?, ?, ?, ?)",
            [unit_id, None, "reviewed", "Pipeline", json.dumps(content)],
        )
        con.execute(
            "INSERT INTO teaching_unit_reviews VALUES (?, ?, ?, ?, ?, ?, ?)",
            [f"review-{index}", unit_id, "keep", 0.9, 0.9, "reviewed", "2025-01-01"],
        )
    con.close()

    prefix = tmp_path / "duplicate_export"
    monkeypatch.setattr(
        sys,
        "argv",
        ["export_training_ready_units.py", "--db", str(db_path), "--output-prefix", str(prefix)],
    )
    export_main()

    accepted = (tmp_path / "duplicate_export.accepted.jsonl").read_text(encoding="utf-8")
    review = [
        json.loads(line)
        for line in (tmp_path / "duplicate_export.review.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    report = json.loads(
        (tmp_path / "duplicate_export.quality-report.json").read_text(encoding="utf-8")
    )
    assert accepted == ""
    assert len(review) == 2
    assert all("review_duplicate" in row["quality_flags"] for row in review)
    assert report["exact_duplicate_groups"] == 1
    assert report["counts"]["accepted"] == 0


def test_ingest_preserves_provenance_in_db_content(tmp_path, monkeypatch):
    import duckdb

    source = tmp_path / "lesson.txt"
    source.write_text("A source for the ingestion provenance test.", encoding="utf-8")
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    input_path = tmp_path / "teaching_units.jsonl"
    input_path.write_text(
        json.dumps(
            {
                "unit_id": "unit_stable-ingest",
                "topic": "Ingestion",
                "core_idea": "Provenance survives database ingest.",
                "source_file": source.name,
                "source_path": str(source),
                "source_sha256": source_hash,
                "extraction_method": "speech_transcription",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "data_curator.db"
    con = duckdb.connect(str(db_path))
    con.execute(
        "CREATE TABLE teaching_units (unit_id VARCHAR, source_file VARCHAR, unit_type VARCHAR, topic VARCHAR, content JSON, created_at TIMESTAMP)"
    )
    con.close()

    monkeypatch.setattr(ingest_units, "DB_PATH", db_path)
    monkeypatch.setattr(ingest_units, "JSONL_PATH", input_path)
    ingest_units.ingest()

    con = duckdb.connect(str(db_path), read_only=True)
    stored_id, stored = con.execute("SELECT unit_id, content FROM teaching_units").fetchone()
    con.close()
    content = json.loads(stored)
    assert content["source_sha256"] == source_hash
    assert content["extraction_method"] == "speech_transcription"
    assert content["raw"]["source_sha256"] == source_hash
    assert content["unit_id"] == "unit_stable-ingest"
    assert stored_id == str(uuid5(NAMESPACE_URL, "https://chappie.local/unit/unit_stable-ingest"))
