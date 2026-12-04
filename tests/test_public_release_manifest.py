from __future__ import annotations

from pathlib import Path

from scripts.generate_public_release_manifest import build_inventory


def test_manifest_inventory_hashes_public_files_and_excludes_generated_manifests(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("public\n", encoding="utf-8")
    (tmp_path / "PUBLIC_RELEASE_MANIFEST.json").write_text("old\n", encoding="utf-8")
    (tmp_path / "PUBLIC_RELEASE_MANIFEST.md").write_text("old\n", encoding="utf-8")

    inventory = build_inventory(
        tmp_path,
        paths=["README.md", "PUBLIC_RELEASE_MANIFEST.json", "PUBLIC_RELEASE_MANIFEST.md"],
    )

    assert list(inventory) == ["README.md"]
    assert len(inventory["README.md"]) == 64
