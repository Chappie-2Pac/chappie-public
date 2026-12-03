from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]


def test_release_metadata_is_synchronized() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    config = (ROOT / "chappie_core" / "config.py").read_text(encoding="utf-8")
    self_description = (ROOT / "chappie_core" / "self_description.py").read_text(
        encoding="utf-8"
    )
    project_docs = (ROOT / "CHAPPIE_PROJEKT_DOKUMENTATION.md").read_text(
        encoding="utf-8"
    )
    version_match = re.search(r'^version\s*=\s*"([^"]+)"$', pyproject, re.MULTILINE)
    assert version_match is not None
    expected_version = version_match.group(1)

    assert "Development Status :: 4 - Beta" in pyproject
    assert readme.startswith("# Chappie 1.0\nChappie_1.0")
    assert f'system_version: str = "{expected_version}"' in config
    assert f'"version": "{expected_version}"' in self_description
    assert f"Status: `{expected_version}`" in project_docs
    assert (ROOT / "CHANGELOG.md").exists()
    assert "1.0.0" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Chappie Proprietary Source License" in license_text
