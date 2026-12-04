from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "transcribe_media.py"


def _write_jsonl(path: Path, items: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def _load_transcribe_module():
    spec = importlib.util.spec_from_file_location("transcribe_media", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Failed to load transcribe_media module.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_transcribe_media_text_html(tmp_path: Path) -> None:
    txt_path = tmp_path / "sample.txt"
    html_path = tmp_path / "sample.html"
    json_path = tmp_path / "sample.json"

    txt_path.write_text("Hello text world.", encoding="utf-8")
    html_path.write_text("<html><body><h1>Title</h1><p>Body</p></body></html>", encoding="utf-8")
    json_path.write_text('{"key": "value"}', encoding="utf-8")

    input_path = tmp_path / "input.jsonl"
    output_path = tmp_path / "output.jsonl"
    _write_jsonl(
        input_path,
        [
            {"path": str(txt_path), "name": txt_path.name},
            {"path": str(html_path), "name": html_path.name},
            {"path": str(json_path), "name": json_path.name},
        ],
    )

    subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--max-chars",
            "10000",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    records = {}
    for line in output_path.read_text(encoding="utf-8").splitlines():
        payload = json.loads(line)
        records[payload["name"]] = payload

    assert set(records) == {"sample.txt", "sample.html", "sample.json"}
    assert records["sample.txt"]["type"] == "text"
    assert "hello text world" in records["sample.txt"]["text"].lower()
    assert records["sample.html"]["type"] == "html"
    assert "title" in records["sample.html"]["text"].lower()
    assert records["sample.json"]["type"] == "json"


def test_parse_pdfimages_list() -> None:
    module = _load_transcribe_module()
    sample = """
page   num  type   width height color comp bpc  enc interp  object ID x-ppi y-ppi size ratio
--------------------------------------------------------------------------------------------
   1     0 image   1650   2340  rgb   3   8  jpeg   no         12  0   300   300 123k 1.0%
   2     1 image    800    600  rgb   3   8  jpeg   no         15  0   150   150  40k 0.2%
   2     2 image   1200    900  rgb   3   8  jpeg   no         18  0   150   150  60k 0.3%
"""
    entries = module._parse_pdfimages_list(sample)
    assert [item["page"] for item in entries] == [1, 2, 2]
    assert entries[0]["width"] == 1650
    assert entries[0]["height"] == 2340


def test_transcribe_media_per_file_output(tmp_path: Path) -> None:
    txt_path = tmp_path / "big.txt"
    txt_path.write_text("chunk " * 500, encoding="utf-8")

    input_path = tmp_path / "input.jsonl"
    output_path = tmp_path / "output.jsonl"
    output_dir = tmp_path / "parts"
    _write_jsonl(
        input_path,
        [
            {"path": str(txt_path), "name": txt_path.name},
        ],
    )

    subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--output-mode",
            "per-file",
            "--output-dir",
            str(output_dir),
            "--max-chars",
            "200",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    parts = list(output_dir.glob("*.jsonl"))
    assert len(parts) == 1
    lines = parts[0].read_text(encoding="utf-8").splitlines()
    assert len(lines) > 1
    first = json.loads(lines[0])
    assert first["chunk_index"] == 1
    assert first["chunk_total"] == len(lines)


def test_transcribe_media_denylist_skip(tmp_path: Path) -> None:
    txt_path = tmp_path / "sample.txt"
    txt_path.write_text("Hello denylist.", encoding="utf-8")

    input_path = tmp_path / "input.jsonl"
    output_path = tmp_path / "output.jsonl"
    denylist_path = tmp_path / "denylist.txt"
    _write_jsonl(
        input_path,
        [
            {"path": str(txt_path), "name": txt_path.name},
        ],
    )
    denylist_path.write_text(str(txt_path) + "\n", encoding="utf-8")

    subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--denylist-path",
            str(denylist_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert output_path.exists()
    assert output_path.read_text(encoding="utf-8").strip() == ""
