from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.prepare_public_release import _rewrite_text
from scripts.prepare_public_release import _write_file
from scripts.prepare_public_release import build_release
from scripts.prepare_public_release import LEGACY_OLLAMA_PATHS
from scripts.prepare_public_release import _git
from scripts.prepare_public_release import _require_final_release_gate
from scripts.prepare_public_release import _is_excluded
from scripts.prepare_public_release import _ensure_release_source_matches_commit
from scripts.prepare_public_release import _review_artifact_path
from scripts.prepare_public_release import _resolve_commit


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_release_rewrite_synchronizes_version_metadata() -> None:
    assert "Release baseline: 1.2.3." in _rewrite_text(
        "README.md", "Release baseline: 1.0.0.\n", "1.2.3"
    )
    assert 'system_version: str = "1.2.3"' in _rewrite_text(
        "chappie_core/config.py", '    system_version: str = "1.0.0"\n', "1.2.3"
    )
    assert '"version": "1.2.3"' in _rewrite_text(
        "chappie_core/self_description.py", '        "version": "1.0.0",\n', "1.2.3"
    )
    assert "Status: `1.2.3`" in _rewrite_text(
        "CHAPPIE_PROJEKT_DOKUMENTATION.md", "Status: `1.0.0`\n", "1.2.3"
    )


def test_release_export_preserves_git_executable_bit(tmp_path: Path) -> None:
    executable = tmp_path / "scripts" / "run_tool.py"
    regular = tmp_path / "README.md"

    _write_file(tmp_path, "scripts/run_tool.py", b"print('ok')\n", source_mode=0o755)
    _write_file(tmp_path, "README.md", b"readme\n", source_mode=0o644)

    assert executable.stat().st_mode & 0o111
    assert not (regular.stat().st_mode & 0o111)


def test_public_release_build_is_source_only_and_contains_release_contract(tmp_path: Path) -> None:
    if not (Path(__file__).resolve().parents[1] / ".git").exists():
        pytest.skip("source-only release staging has no Git metadata")

    output = tmp_path / "public-release"
    result = build_release(output, source_ref="HEAD", version="1.2.3")

    assert result["included_file_count"] > 0
    assert (output / "README.md").read_text(encoding="utf-8").startswith("# Chappie 1.0")
    assert (output / "pyproject.toml").read_text(encoding="utf-8").count('version = "1.2.3"') == 1
    assert (output / "scripts" / "run_chappie.py").exists()
    assert (output / "scripts" / "diagnostics.py").stat().st_mode & 0o111
    assert (output / "PUBLIC_RELEASE_MANIFEST.json").exists()

    exported = {path.relative_to(output).as_posix() for path in output.rglob("*") if path.is_file()}
    assert all("AGENTS.md" not in path for path in exported)
    storage_files = {path for path in exported if path.startswith("storage/")}
    assert all(".example" in Path(path).name for path in storage_files)
    assert all(not path.startswith(".venv/") for path in exported)
    assert "scripts/prepare_public_release.py" in exported
    assert not (set(LEGACY_OLLAMA_PATHS) & exported)


def test_final_1_0_release_requires_completed_gate(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="requires --handoff-validation"):
        build_release(tmp_path / "public-release", source_ref="HEAD", version="1.0.0")


def test_final_1_0_release_rejects_unverifiable_gate_reports(tmp_path: Path) -> None:
    handoff = tmp_path / "handoff-validation.json"
    promotion = tmp_path / "promotion.json"
    packet_hash = "a" * 64
    records_hash = "b" * 64
    source_commit = "a" * 40
    handoff.write_text(
        json.dumps({
            "schema": "teaching-unit-review-handoff-validation-v1",
            "source_commit": source_commit,
            "status": "ok",
            "human_gate": "pass",
            "promotion": "blocked",
            "errors": [],
            "review_outputs": {
                "reviewer_a": "present",
                "reviewer_b": "present",
                "agreement": "present",
                "control_gold": "present",
            },
            "artifact_hashes": {"packet": packet_hash, "records": records_hash},
        }) + "\n",
        encoding="utf-8",
    )
    promotion.write_text(
        json.dumps({
            "schema": "teaching-unit-promotion-v1",
            "status": "pass",
            "promotion": "eligible_for_training",
            "errors": [],
            "counts": {"packet": 220, "records": 220},
            "packet_sha256": packet_hash,
            "records_sha256": records_hash,
            "control_gold_sha256": "c" * 64,
            "agreement": {"status": "pass"},
        }) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="handoff manifest"):
        _require_final_release_gate(
            handoff_validation=handoff,
            promotion_report=promotion,
            source_commit=source_commit,
        )


def test_final_1_0_release_rejects_source_commit_mismatch(tmp_path: Path) -> None:
    handoff = tmp_path / "handoff-validation.json"
    promotion = tmp_path / "promotion.json"
    handoff.write_text(
        json.dumps({
            "schema": "teaching-unit-review-handoff-validation-v1",
            "source_commit": "a" * 40,
            "status": "ok",
            "human_gate": "pass",
            "promotion": "blocked",
            "errors": [],
            "review_outputs": {
                "reviewer_a": "present",
                "reviewer_b": "present",
                "agreement": "present",
                "control_gold": "present",
            },
            "artifact_hashes": {},
        }) + "\n",
        encoding="utf-8",
    )
    promotion.write_text("{}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="different source commit"):
        _require_final_release_gate(
            handoff_validation=handoff,
            promotion_report=promotion,
            source_commit="b" * 40,
        )


def test_final_1_0_release_revalidates_current_handoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_commit = "a" * 40
    manifest = tmp_path / "handoff-manifest.json"
    manifest.write_text("{}\n", encoding="utf-8")
    handoff = tmp_path / "handoff-validation.json"
    handoff.write_text(
        json.dumps({
            "schema": "teaching-unit-review-handoff-validation-v1",
            "source_commit": source_commit,
            "input": str(manifest),
            "manifest_sha256": _sha(manifest),
            "status": "ok",
            "human_gate": "pass",
            "promotion": "blocked",
            "errors": [],
            "review_outputs": {},
            "artifact_hashes": {},
        }) + "\n",
        encoding="utf-8",
    )
    promotion = tmp_path / "promotion.json"
    promotion.write_text("{}\n", encoding="utf-8")

    monkeypatch.setattr(
        "scripts.validate_review_handoff.validate_manifest",
        lambda _path: {
            "status": "invalid",
            "human_gate": "blocked",
            "manifest_sha256": _sha(manifest),
            "source_commit": source_commit,
        },
    )

    with pytest.raises(ValueError, match="do not currently prove"):
        _require_final_release_gate(
            handoff_validation=handoff,
            promotion_report=promotion,
            source_commit=source_commit,
        )


def test_public_release_resolves_tree_reference_to_commit() -> None:
    if not (Path(__file__).resolve().parents[1] / ".git").exists():
        pytest.skip("Git reference resolution requires the source checkout")
    assert _resolve_commit("HEAD^{tree}") == _git("rev-parse", "HEAD")


def test_generated_manifests_are_not_source_inventory_entries() -> None:
    assert _is_excluded("PUBLIC_RELEASE_MANIFEST.json")
    assert _is_excluded("PUBLIC_RELEASE_MANIFEST.md")


def test_final_release_source_guard_rejects_untracked_exportable_files(monkeypatch) -> None:
    def fake_git(*args: str) -> str:
        if args[:2] == ("cat-file", "-e"):
            return ""
        if args[:2] == ("diff", "--name-only"):
            return ""
        if args[:2] == ("ls-files", "--others"):
            return "scripts/review_provenance.py\n"
        raise AssertionError(args)

    monkeypatch.setattr("scripts.prepare_public_release._git", fake_git)

    with pytest.raises(ValueError, match="working tree differs"):
        _ensure_release_source_matches_commit("a" * 40)


def test_optional_missing_adjudication_is_allowed(tmp_path: Path) -> None:
    assert _review_artifact_path(
        {"adjudication": {"path": str(tmp_path / "not-created.json")}},
        "adjudication",
        base_dir=tmp_path,
        required=False,
    ) is None
