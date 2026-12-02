from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_packaging_license_file_is_present_and_nonempty():
    license_path = ROOT / "LICENSE"
    assert license_path.is_file()
    assert license_path.read_text(encoding="utf-8").strip()


def test_pyproject_references_existing_license_file():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'license = { file = "LICENSE" }' in pyproject
