from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def _read_jsonl(path: Path) -> list[dict]:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        records.append(json.loads(line))
    return records


def test_filter_by_keywords_basic(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("alpha beta", encoding="utf-8")
    (tmp_path / "b.txt").write_text("gamma", encoding="utf-8")
    (tmp_path / "c.md").write_text("alpha", encoding="utf-8")
    (tmp_path / "skip.bin").write_bytes(b"\x00\x01\x02")

    output_path = tmp_path / "matches.jsonl"
    allowlist_path = tmp_path / "allow.txt"
    script = Path(__file__).resolve().parents[1] / "scripts" / "filter_by_keywords.py"

    subprocess.run(
        [
            sys.executable,
            str(script),
            "--source",
            str(tmp_path),
            "--keywords",
            "alpha",
            "--output",
            str(output_path),
            "--allowlist-out",
            str(allowlist_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    records = _read_jsonl(output_path)
    names = {item["name"] for item in records}
    assert names == {"a.txt", "c.md"}

    allowlist = {line.strip() for line in allowlist_path.read_text(encoding="utf-8").splitlines()}
    assert any(path.endswith("a.txt") for path in allowlist)
    assert any(path.endswith("c.md") for path in allowlist)


def test_filter_by_keywords_exclude(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("alpha beta", encoding="utf-8")
    (tmp_path / "c.md").write_text("alpha", encoding="utf-8")

    output_path = tmp_path / "matches.jsonl"
    script = Path(__file__).resolve().parents[1] / "scripts" / "filter_by_keywords.py"

    subprocess.run(
        [
            sys.executable,
            str(script),
            "--source",
            str(tmp_path),
            "--keywords",
            "alpha",
            "--exclude-keywords",
            "beta",
            "--output",
            str(output_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    records = _read_jsonl(output_path)
    names = {item["name"] for item in records}
    assert names == {"c.md"}
