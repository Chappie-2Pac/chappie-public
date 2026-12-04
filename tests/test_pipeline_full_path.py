from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec


def _pipeline(tmp_path: Path, *, curator_root: Path | None = None) -> DataCurationPipeline:
    root = curator_root or (tmp_path / "curator")
    root.mkdir(parents=True, exist_ok=True)
    return DataCurationPipeline(
        PipelineSpec(
            task="full-pipeline-regression",
            workspace_root=tmp_path / "runs",
            curator_root=root,
            run_id="regression",
            locks_enabled=False,
            steps=[],
            external_teach_extractor=True,
        )
    )


def test_transcript_merge_keeps_all_records_and_adds_provenance(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)

    source = tmp_path / "lesson.wav"
    source.write_bytes(b"not a real audio file; provenance fixture")
    transcript = pipeline.workspace / "transcribed_text.jsonl"
    transcript.write_text(
        "\n".join(
            [
                json.dumps({"path": str(source), "text": "first line"}),
                json.dumps({"path": str(source), "text": "second line"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    extracted = pipeline.workspace / "extracted_text.jsonl"
    pipeline.outputs["transcribed_text"] = str(transcript)
    pipeline.outputs["extracted_text"] = str(extracted)

    assert pipeline._merge_transcriptions() is True

    rows = [json.loads(line) for line in extracted.read_text(encoding="utf-8").splitlines()]
    assert [row["text"] for row in rows] == ["first line", "second line"]
    expected_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    assert all(row["source_sha256"] == expected_hash for row in rows)
    assert all(row["extraction_method"] == "speech_transcription" for row in rows)


def test_transcript_merge_handles_empty_input_without_unbound_local(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    transcript = pipeline.workspace / "transcribed_text.jsonl"
    transcript.write_text("\n  \n", encoding="utf-8")
    extracted = pipeline.workspace / "extracted_text.jsonl"
    pipeline.outputs["transcribed_text"] = str(transcript)
    pipeline.outputs["extracted_text"] = str(extracted)

    assert pipeline._merge_transcriptions() is True
    assert extracted.read_text(encoding="utf-8") == ""


def test_transcript_merge_replaces_existing_records_for_same_source(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)

    source = tmp_path / "lesson.pdf"
    source.write_bytes(b"source")
    expected_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    extracted = pipeline.workspace / "extracted_text.jsonl"
    extracted.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "source_path": str(source),
                        "source_sha256": expected_hash,
                        "text": "native extraction",
                    }
                ),
                json.dumps(
                    {
                        "source_path": str(tmp_path / "other.md"),
                        "text": "unrelated extraction",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    transcript = pipeline.workspace / "transcribed_text.jsonl"
    transcript.write_text(
        json.dumps({"path": str(source), "text": "preferred OCR"}) + "\n",
        encoding="utf-8",
    )
    pipeline.outputs["extracted_text"] = str(extracted)
    pipeline.outputs["transcribed_text"] = str(transcript)

    assert pipeline._merge_transcriptions() is True

    rows = [json.loads(line) for line in extracted.read_text(encoding="utf-8").splitlines()]
    assert [row["text"] for row in rows] == ["unrelated extraction", "preferred OCR"]
    assert rows[-1]["source_sha256"] == expected_hash


def test_full_export_materializes_canonical_training_ready_units(tmp_path: Path) -> None:
    curator_root = tmp_path / "curator"
    curator_root.mkdir()
    export_script = curator_root / "export_training_ready_units.py"
    export_script.write_text("# exercised through the pipeline stub\n", encoding="utf-8")
    pipeline = _pipeline(tmp_path, curator_root=curator_root)
    (pipeline.workspace / "data_curator.db").parent.mkdir(parents=True, exist_ok=True)
    (pipeline.workspace / "data_curator.db").write_bytes(b"fixture")
    pipeline._write_ingest_marker(pipeline._ingest_marker_path(), 1)
    accepted = {"id": "accepted-1", "text": "accepted"}

    def fake_run_script(script: Path, *, extra_args=None, **_kwargs) -> None:
        assert script == export_script
        assert extra_args is not None
        prefix = Path(extra_args[extra_args.index("--output-prefix") + 1])
        prefix.parent.mkdir(parents=True, exist_ok=True)
        prefix.with_name(f"{prefix.name}.accepted.jsonl").write_text(
            json.dumps(accepted) + "\n", encoding="utf-8"
        )
        prefix.with_name(f"{prefix.name}.review.jsonl").write_text("", encoding="utf-8")
        prefix.with_name(f"{prefix.name}.rejected.jsonl").write_text("", encoding="utf-8")
        prefix.with_name(f"{prefix.name}.quality-report.json").write_text(
            "{}\n", encoding="utf-8"
        )

    pipeline._run_script = fake_run_script  # type: ignore[method-assign]
    pipeline.step_export_ready()

    canonical = pipeline.workspace / "training_ready_units.jsonl"
    accepted_path = pipeline.workspace / "training_ready_units.accepted.jsonl"
    assert canonical.read_text(encoding="utf-8") == accepted_path.read_text(encoding="utf-8")
    assert pipeline.outputs["training_ready_units"] == str(canonical)
    assert pipeline.outputs["training_ready_units_accepted"] == str(accepted_path)
    assert pipeline.stats["export_ready"]["records"] == 1


def test_full_export_passes_operator_curated_approval_explicitly(tmp_path: Path) -> None:
    curator_root = tmp_path / "curator"
    curator_root.mkdir()
    export_script = curator_root / "export_training_ready_units.py"
    export_script.write_text("# exercised through the pipeline stub\n", encoding="utf-8")
    pipeline = _pipeline(tmp_path, curator_root=curator_root)
    pipeline.spec.operator_curated_sources = True
    (pipeline.workspace / "data_curator.db").parent.mkdir(parents=True, exist_ok=True)
    (pipeline.workspace / "data_curator.db").write_bytes(b"fixture")
    pipeline._write_ingest_marker(pipeline._ingest_marker_path(), 1)

    def fake_run_script(script: Path, *, extra_args=None, **_kwargs) -> None:
        assert script == export_script
        assert extra_args is not None
        assert "--operator-curated" in extra_args
        prefix = Path(extra_args[extra_args.index("--output-prefix") + 1])
        prefix.parent.mkdir(parents=True, exist_ok=True)
        prefix.with_name(f"{prefix.name}.accepted.jsonl").write_text(
            json.dumps({"id": "accepted-operator"}) + "\n", encoding="utf-8"
        )
        prefix.with_name(f"{prefix.name}.review.jsonl").write_text("", encoding="utf-8")
        prefix.with_name(f"{prefix.name}.rejected.jsonl").write_text("", encoding="utf-8")

    pipeline._run_script = fake_run_script  # type: ignore[method-assign]
    pipeline.step_export_ready()

    assert pipeline.stats["export_ready"]["approval_mode"] == "operator_curated_source_set"


def test_full_export_blocks_empty_accepted_dataset(tmp_path: Path) -> None:
    curator_root = tmp_path / "curator"
    curator_root.mkdir()
    export_script = curator_root / "export_training_ready_units.py"
    export_script.write_text("# export fixture\n", encoding="utf-8")
    pipeline = _pipeline(tmp_path, curator_root=curator_root)
    (pipeline.workspace / "data_curator.db").parent.mkdir(parents=True, exist_ok=True)
    (pipeline.workspace / "data_curator.db").write_bytes(b"fixture")
    pipeline._write_ingest_marker(pipeline._ingest_marker_path(), 1)

    def fake_run_script(script: Path, *, extra_args=None, **_kwargs) -> None:
        prefix = Path(extra_args[extra_args.index("--output-prefix") + 1])
        prefix.parent.mkdir(parents=True, exist_ok=True)
        prefix.with_name(f"{prefix.name}.accepted.jsonl").write_text("", encoding="utf-8")
        prefix.with_name(f"{prefix.name}.review.jsonl").write_text(
            json.dumps({"id": "review-1"}) + "\n", encoding="utf-8"
        )
        prefix.with_name(f"{prefix.name}.rejected.jsonl").write_text("", encoding="utf-8")

    pipeline._run_script = fake_run_script  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="no accepted teaching units"):
        pipeline.step_export_ready()

    assert pipeline.stats["export_ready"]["blocked_empty_accepted"] is True
    assert not (pipeline.workspace / "training_ready_units.jsonl").exists()


def test_training_gate_drops_quality_review_rows_before_custom_training(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    dataset = pipeline.workspace / "quality_filtered.jsonl"
    dataset.write_text(
        "\n".join(
            [
                json.dumps({"id": "accepted", "text": "accepted", "quality_status": "accepted"}),
                json.dumps({"id": "review", "text": "review", "quality_status": "review"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    filtered = pipeline._materialize_training_dataset(dataset)
    rows = [json.loads(line) for line in filtered.read_text(encoding="utf-8").splitlines()]
    assert [row["id"] for row in rows] == ["accepted"]
    assert pipeline.stats["training_dataset_gate"]["review_or_rejected_records_dropped"] == 1


def test_relative_training_dataset_resolves_workspace_then_project_cwd(tmp_path: Path, monkeypatch) -> None:
    pipeline = _pipeline(tmp_path)
    pipeline.spec.training_dataset = "fixtures/accepted.jsonl"
    monkeypatch.chdir(tmp_path)
    fixture = tmp_path / "fixtures" / "accepted.jsonl"
    fixture.parent.mkdir(parents=True, exist_ok=True)
    fixture.write_text(json.dumps({"quality_status": "accepted"}) + "\n", encoding="utf-8")

    assert pipeline._resolve_training_dataset() == fixture


def test_resume_ingest_marker_checks_database_count_and_input_hash(tmp_path: Path) -> None:
    import duckdb

    pipeline = _pipeline(tmp_path)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    input_path = pipeline.workspace / "teaching_units.jsonl"
    input_path.write_text(json.dumps({"unit_id": "u1"}) + "\n", encoding="utf-8")
    db_path = pipeline.workspace / "data_curator.db"
    con = duckdb.connect(str(db_path))
    con.execute("CREATE TABLE teaching_units (unit_id VARCHAR)")
    con.execute("INSERT INTO teaching_units VALUES ('u1')")
    con.close()
    pipeline._write_ingest_marker(pipeline._ingest_marker_path(), 1)

    assert pipeline._ingest_marker_valid() is True
    input_path.write_text(json.dumps({"unit_id": "changed"}) + "\n", encoding="utf-8")
    assert pipeline._ingest_marker_valid() is False


def test_resume_export_checks_report_and_database_hash(tmp_path: Path) -> None:
    curator_root = tmp_path / "curator"
    curator_root.mkdir()
    (curator_root / "export_training_ready_units.py").write_text("# fixture\n", encoding="utf-8")
    pipeline = DataCurationPipeline(
        PipelineSpec(
            task="resume-export-regression",
            workspace_root=tmp_path / "runs",
            curator_root=curator_root,
            run_id="resume-export",
            locks_enabled=False,
            resume=True,
        )
    )
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    db_path = pipeline.workspace / "data_curator.db"
    db_path.write_bytes(b"database snapshot")
    accepted = pipeline.workspace / "training_ready_units.accepted.jsonl"
    canonical = pipeline.workspace / "training_ready_units.jsonl"
    accepted.write_text(json.dumps({"id": "u1"}) + "\n", encoding="utf-8")
    canonical.write_text(accepted.read_text(encoding="utf-8"), encoding="utf-8")
    (pipeline.workspace / "training_ready_units.quality-report.json").write_text(
        json.dumps(
            {
                "counts": {"accepted": 1},
                "input_db_sha256": pipeline._hash_file(db_path),
            }
        )
        + "\n",
        encoding="utf-8",
    )

    assert pipeline._skip_reason("export_ready") == "outputs_present"
    db_path.write_bytes(b"changed database snapshot")
    assert pipeline._skip_reason("export_ready") is None


def test_full_export_reports_missing_ingest_prerequisites(tmp_path: Path) -> None:
    curator_root = tmp_path / "curator"
    curator_root.mkdir()
    (curator_root / "export_training_ready_units.py").write_text(
        "# export fixture\n", encoding="utf-8"
    )
    pipeline = _pipeline(tmp_path, curator_root=curator_root)

    with pytest.raises(RuntimeError, match="requires the curator database"):
        pipeline.step_export_ready()


def test_extract_step_fails_on_unrecovered_diagnostics(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    extract_script = pipeline.spec.curator_root / "extract_content.py"
    extract_script.write_text("# extraction fixture\n", encoding="utf-8")
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    candidates = pipeline.workspace / "train_candidates.jsonl"
    candidates.write_text(
        json.dumps({"path": str(tmp_path / "broken.pdf"), "name": "broken.pdf"}) + "\n",
        encoding="utf-8",
    )
    report = pipeline.workspace / "extract_errors.jsonl"

    def fake_run_script(_script: Path, *, extra_args=None, **_kwargs) -> None:
        assert extra_args is not None
        report.write_text(
            json.dumps(
                {
                    "path": str(tmp_path / "broken.pdf"),
                    "stage": "ocrmypdf",
                    "error": "ocrmypdf_not_available",
                    "recovered": False,
                }
            )
            + "\n",
            encoding="utf-8",
        )

    pipeline._run_script = fake_run_script  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="Content extraction failed"):
        pipeline.step_extract()

    assert pipeline.stats["extract"]["failures"] == 1
    assert pipeline.stats["extract"]["errors"] == 1


def test_extract_stats_separate_recovered_fallbacks(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    report = pipeline.workspace / "extract_errors.jsonl"
    report.write_text(
        "\n".join(
            [
                json.dumps({"error": "suspicious_text", "recovered": True}),
                json.dumps({"error": "pdftotext_empty", "recovered": True}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    pipeline.outputs["extract_errors"] = str(report)

    pipeline._update_extract_stats()

    assert pipeline.stats["extract"] == {
        "diagnostics": 2,
        "recoveries": 2,
        "failures": 0,
        "errors": 0,
        "error_report": str(report),
    }


def test_extract_step_continues_after_explicit_source_quarantine(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    extract_script = pipeline.spec.curator_root / "extract_content.py"
    extract_script.write_text("# extraction fixture\n", encoding="utf-8")
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    candidates = pipeline.workspace / "train_candidates.jsonl"
    candidates.write_text(
        json.dumps({"path": str(tmp_path / "corrupt.txt"), "name": "corrupt.txt"}) + "\n",
        encoding="utf-8",
    )
    report = pipeline.workspace / "extract_errors.jsonl"

    def fake_run_script(_script: Path, *, extra_args=None, **_kwargs) -> None:
        assert extra_args is not None
        report.write_text(
            json.dumps(
                {
                    "path": str(tmp_path / "corrupt.txt"),
                    "stage": "integrity",
                    "error": "source_contains_nul",
                    "quarantined": True,
                    "recovered": False,
                }
            )
            + "\n",
            encoding="utf-8",
        )

    pipeline._run_script = fake_run_script  # type: ignore[method-assign]

    pipeline.step_extract()

    assert pipeline.stats["extract"]["failures"] == 0
    assert pipeline.stats["extract"]["quarantined"] == 1


def test_full_teaching_consumes_deduplicated_chunk_output(tmp_path: Path) -> None:
    curator_root = tmp_path / "curator"
    curator_root.mkdir()
    teaching_script = curator_root / "teaching_unit_extractor.py"
    teaching_script.write_text("# exercised through the pipeline stub\n", encoding="utf-8")
    pipeline = _pipeline(tmp_path, curator_root=curator_root)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    deduped = pipeline.workspace / "train_chunks_dedup.jsonl"
    deduped.write_text(
        json.dumps(
            {
                "text": "A sufficiently long chunk for the teaching extractor.",
                "source_path": str(tmp_path / "lesson.md"),
                "chunk_index": 1,
                "chunk_total": 1,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    pipeline.outputs["train_chunks_dedup"] = str(deduped)
    calls: list[list[str]] = []

    def fake_run_script(script: Path, *, extra_args=None, **_kwargs) -> None:
        assert script == teaching_script
        assert extra_args is not None
        calls.append(list(extra_args))
        output = Path(extra_args[extra_args.index("--output") + 1])
        output.write_text(json.dumps({"id": "unit-1"}) + "\n", encoding="utf-8")

    pipeline._run_script = fake_run_script  # type: ignore[method-assign]
    pipeline._split_teaching_units = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    pipeline.step_teach()

    assert calls == [
        ["--input", str(deduped), "--output", str(pipeline.workspace / "teaching_units.jsonl")]
    ]
    assert pipeline.outputs["teaching_input"] == str(deduped)


def test_full_teach_consumes_deduplicated_chunk_output(tmp_path: Path) -> None:
    curator_root = tmp_path / "curator"
    curator_root.mkdir()
    extractor = curator_root / "teaching_unit_extractor.py"
    extractor.write_text("# exercised through the pipeline stub\n", encoding="utf-8")
    pipeline = _pipeline(tmp_path, curator_root=curator_root)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    dedup_path = pipeline.workspace / "train_chunks_dedup.jsonl"
    dedup_path.write_text(
        json.dumps({"source_path": "lesson.txt", "text": "deduplicated content"}) + "\n",
        encoding="utf-8",
    )
    extracted_path = pipeline.workspace / "extracted_text.jsonl"
    extracted_path.write_text(
        json.dumps({"source_path": "lesson.txt", "text": "raw content"}) + "\n",
        encoding="utf-8",
    )
    pipeline.outputs["train_chunks_dedup"] = str(dedup_path)
    pipeline.outputs["extracted_text"] = str(extracted_path)
    calls = []

    def fake_run_script(script: Path, *, extra_args=None, **_kwargs) -> None:
        calls.append((script, list(extra_args or [])))
        output = Path(extra_args[extra_args.index("--output") + 1])
        output.write_text(json.dumps({"id": "unit-1"}) + "\n", encoding="utf-8")

    pipeline._run_script = fake_run_script  # type: ignore[method-assign]
    pipeline._split_teaching_units = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    pipeline.step_teach()

    assert calls == [
        (
            extractor,
            [
                "--input",
                str(dedup_path),
                "--output",
                str(pipeline.workspace / "teaching_units.jsonl"),
            ],
        )
    ]
    assert pipeline.outputs["teaching_input"] == str(dedup_path)


def test_full_pipeline_uses_deterministic_teach_by_default(tmp_path: Path) -> None:
    curator_root = tmp_path / "curator"
    curator_root.mkdir()
    (curator_root / "teaching_unit_extractor.py").write_text(
        "# historical Ollama extractor\n", encoding="utf-8"
    )
    source = tmp_path / "lesson.md"
    source.write_text("A sufficiently long deterministic lesson. " * 20, encoding="utf-8")
    pipeline = DataCurationPipeline(
        PipelineSpec(
            task="deterministic-full-teach",
            workspace_root=tmp_path / "runs",
            curator_root=curator_root,
            run_id="deterministic",
            locks_enabled=False,
        )
    )
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    (pipeline.workspace / "scan_index.jsonl").write_text(
        json.dumps({"path": str(source)}) + "\n", encoding="utf-8"
    )
    calls: list[Path] = []

    def fake_run_script(script: Path, *, extra_args=None, **_kwargs) -> None:
        calls.append(script)
        output = Path(extra_args[extra_args.index("--output") + 1])
        output.write_text(
            json.dumps(
                {
                    "instruction": "Extract facts from the source.",
                    "input": "A sufficiently long deterministic lesson.",
                    "output": "- A sufficiently long deterministic lesson.",
                }
            )
            + "\n",
            encoding="utf-8",
        )

    pipeline._run_script = fake_run_script  # type: ignore[method-assign]
    pipeline._split_teaching_units = lambda *_args, **_kwargs: None  # type: ignore[method-assign]

    pipeline.step_teach()

    assert calls
    assert calls[0].name == "build_teaching_units.py"
    assert pipeline.stats["teach_backend"] == "deterministic_builder"


def test_deterministic_teach_uses_extracted_output_as_canonical_input(
    tmp_path: Path,
) -> None:
    pipeline = _pipeline(tmp_path)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    extracted = pipeline.workspace / "extracted_text.jsonl"
    transcribed = pipeline.workspace / "transcribed_text.jsonl"
    scan_index = pipeline.workspace / "scan_index.jsonl"
    row = {"source_path": "lesson.pdf", "text": "canonical extracted text"}
    extracted.write_text(json.dumps(row) + "\n", encoding="utf-8")
    transcribed.write_text(
        json.dumps({"source_path": "lesson.pdf", "text": "raw transcript text"})
        + "\n",
        encoding="utf-8",
    )
    scan_index.write_text(json.dumps({"path": "lesson.pdf"}) + "\n", encoding="utf-8")
    pipeline.outputs["extracted_text"] = str(extracted)
    pipeline.outputs["transcribed_text"] = str(transcribed)
    calls: list[list[str]] = []

    def fake_run_script(script: Path, *, extra_args=None, **_kwargs) -> None:
        calls.append(list(extra_args or []))
        output = Path(extra_args[extra_args.index("--output") + 1])
        output.write_text(json.dumps({"id": "unit-1"}) + "\n", encoding="utf-8")

    pipeline._run_script = fake_run_script  # type: ignore[method-assign]
    pipeline._split_teaching_units = lambda *_args, **_kwargs: None  # type: ignore[method-assign]

    pipeline.step_teach()

    assert calls == [
        [
            "--output",
            str(pipeline.workspace / "teaching_units_input_1.jsonl"),
            "--input-jsonl",
            str(extracted),
        ]
    ]
    assert pipeline.stats["teach_input_selection"]["mode"] == "extracted_canonical"


def test_teach_merge_removes_duplicate_stable_units_and_rejects_conflicts(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path, curator_root=tmp_path / "curator")
    first = tmp_path / "first.jsonl"
    second = tmp_path / "second.jsonl"
    output = tmp_path / "merged.jsonl"
    unit = {
        "unit_id": "stable-unit",
        "instruction": "Extract facts.",
        "input": "Rust preserves provenance.",
        "output": "- Rust preserves provenance.",
        "source_id": "src-1",
        "source_path": "lesson.txt",
        "source_file": "lesson.txt",
        "source_sha256": "a" * 64,
        "section": "Lesson",
        "chunk_index": 1,
        "chunk_total": 1,
    }
    first.write_text(json.dumps(unit) + "\n", encoding="utf-8")
    second.write_text(json.dumps({**unit, "extraction_method": "jsonl_input"}) + "\n", encoding="utf-8")

    stats = pipeline._merge_teaching_unit_outputs([first, second], output)
    assert stats == {"records": 1, "duplicates_removed": 1}
    assert len(output.read_text(encoding="utf-8").splitlines()) == 1

    conflicting = tmp_path / "conflicting.jsonl"
    conflicting.write_text(
        json.dumps({**unit, "output": "- Different claim."}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="Conflicting teaching-unit records"):
        pipeline._merge_teaching_unit_outputs([first, conflicting], tmp_path / "conflict.jsonl")
