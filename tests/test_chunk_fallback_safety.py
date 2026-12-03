from __future__ import annotations

import importlib.util
import sys
from types import SimpleNamespace
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "custom-llm-lab" / "data_curator" / "clean_and_chunk.py"


def _load_chunk_module():
    spec = importlib.util.spec_from_file_location("chappie_clean_and_chunk", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_dedup_module():
    script = ROOT / "custom-llm-lab" / "data_curator" / "deduplicate_chunks.py"
    spec = importlib.util.spec_from_file_location("chappie_deduplicate_chunks", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_python_fallback_forces_local_tokenizer(monkeypatch, tmp_path: Path) -> None:
    module = _load_chunk_module()
    input_path = tmp_path / "input.jsonl"
    input_path.write_text('{"text": "local tokenizer test"}\n', encoding="utf-8")
    output_path = tmp_path / "output.jsonl"
    calls = []

    monkeypatch.setattr(module, "_resolve_rust_chunk_bin", lambda _explicit: None)

    def fake_from_pretrained(source, **kwargs):
        calls.append((source, kwargs))
        raise OSError("offline cache miss")

    monkeypatch.setattr(module, "AutoTokenizer", SimpleNamespace(from_pretrained=fake_from_pretrained))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            str(SCRIPT),
            "--engine",
            "python",
            "--input",
            str(input_path),
            "--output",
            str(output_path),
        ],
    )

    with pytest.raises(RuntimeError, match="local tokenizer"):
        module.main()

    assert calls
    assert calls[0][1]["local_files_only"] is True


def test_explicit_rust_engine_does_not_silently_switch_to_python(
    monkeypatch, tmp_path: Path
) -> None:
    module = _load_chunk_module()
    input_path = tmp_path / "input.jsonl"
    input_path.write_text('{"text": "rust engine test"}\n', encoding="utf-8")
    output_path = tmp_path / "output.jsonl"
    monkeypatch.setattr(module, "_resolve_rust_chunk_bin", lambda _explicit: None)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            str(SCRIPT),
            "--engine",
            "rust",
            "--input",
            str(input_path),
            "--output",
            str(output_path),
        ],
    )

    with pytest.raises(RuntimeError, match="pass --engine python explicitly"):
        module.main()


def test_default_rust_chunk_binary_uses_project_target(monkeypatch, tmp_path: Path) -> None:
    module = _load_chunk_module()
    fake_root = tmp_path / "repo"
    fake_script = fake_root / "custom-llm-lab" / "data_curator" / "clean_and_chunk.py"
    fake_script.parent.mkdir(parents=True)
    fake_script.write_text("", encoding="utf-8")
    binary = fake_root / "rust_tools" / "chappie_chunk_engine" / "target" / "release" / "chappie_chunk_engine"
    binary.parent.mkdir(parents=True)
    binary.touch()
    binary.chmod(0o755)
    monkeypatch.setattr(module, "__file__", str(fake_script))
    monkeypatch.delenv("CARGO_TARGET_DIR", raising=False)
    monkeypatch.delenv("CHAPPIE_CHUNK_ENGINE_BIN", raising=False)

    resolved = module._resolve_rust_chunk_bin("")

    assert resolved == binary


def test_chunk_payload_keeps_provenance_and_nested_chunk_indices() -> None:
    module = _load_chunk_module()
    payload = module._chunk_payload(
        {
            "path": "/tmp/lesson.md",
            "source_file": "lesson.md",
            "source_sha256": "a" * 64,
            "extraction_method": "text_local",
            "chunk_index": 2,
            "chunk_total": 4,
            "char_start": 100,
            "char_end": 140,
            "source_locator": {"char_start": 100, "char_end": 140},
            "citation": "lesson.md :: parent [section_chars=100-140]",
            "source_excerpt_sha256": "b" * 64,
        },
        text="chunk body",
        source_key="/tmp/lesson.md",
        language="markdown",
        chunk_index=3,
        chunk_total=7,
    )

    assert payload["source_sha256"] == "a" * 64
    assert payload["extraction_method"] == "text_local"
    assert payload["source_chunk_index"] == 2
    assert payload["source_chunk_total"] == 4
    assert payload["source_chunk_char_start"] == 100
    assert payload["source_chunk_char_end"] == 140
    assert payload["source_chunk_locator"]["char_end"] == 140
    assert payload["source_chunk_citation"].startswith("lesson.md :: parent")
    assert payload["source_chunk_excerpt_sha256"] == "b" * 64
    assert "char_start" not in payload
    assert "char_end" not in payload
    assert payload["chunk_span_scope"] == "input_record_text"
    assert payload["chunk_index"] == 3
    assert payload["chunk_total"] == 7


def test_chunk_input_rejects_invalid_utf8_instead_of_dropping_bytes(tmp_path: Path) -> None:
    module = _load_chunk_module()
    input_path = tmp_path / "invalid.jsonl"
    input_path.write_bytes(b'{"text":"valid"}\xff\n')

    with pytest.raises(UnicodeDecodeError):
        list(module.load_jsonl(input_path))


def test_explicit_rust_dedup_does_not_silently_switch_to_python(
    monkeypatch, tmp_path: Path
) -> None:
    module = _load_dedup_module()
    input_path = tmp_path / "input.jsonl"
    input_path.write_text('{"text": "dedup engine test"}\n', encoding="utf-8")
    output_path = tmp_path / "output.jsonl"
    monkeypatch.setattr(module, "_resolve_rust_dedup_bin", lambda _explicit: None)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            str(module.__file__),
            "--engine",
            "rust",
            "--input",
            str(input_path),
            "--output",
            str(output_path),
        ],
    )

    with pytest.raises(RuntimeError, match="pass --engine python explicitly"):
        module.main()


def test_default_rust_dedup_binary_uses_project_target(monkeypatch, tmp_path: Path) -> None:
    module = _load_dedup_module()
    fake_root = tmp_path / "repo"
    fake_script = fake_root / "custom-llm-lab" / "data_curator" / "deduplicate_chunks.py"
    fake_script.parent.mkdir(parents=True)
    fake_script.write_text("", encoding="utf-8")
    binary = fake_root / "rust_tools" / "chappie_dedup_engine" / "target" / "release" / "chappie_dedup_engine"
    binary.parent.mkdir(parents=True)
    binary.touch()
    binary.chmod(0o755)
    monkeypatch.setattr(module, "__file__", str(fake_script))
    monkeypatch.delenv("CARGO_TARGET_DIR", raising=False)
    monkeypatch.delenv("CHAPPIE_DEDUP_ENGINE_BIN", raising=False)

    resolved = module._resolve_rust_dedup_bin("")

    assert resolved == binary
