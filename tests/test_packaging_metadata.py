from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_packaging_license_file_is_present_and_nonempty():
    license_path = ROOT / "LICENSE"
    assert license_path.is_file()
    assert license_path.read_text(encoding="utf-8").strip()


def test_pyproject_references_existing_license_file():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'license = "LicenseRef-Chappie-Proprietary"' in pyproject
    assert 'license-files = ["LICENSE"]' in pyproject


def test_gpu_extras_pin_linux_x86_torch_to_cuda12_compatible_release():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    expected = (
        "torch==2.9.1; platform_system == 'Linux' and "
        "platform_machine == 'x86_64'"
    )
    llm_block = pyproject.split("llm = [", 1)[1].split("]", 1)[0]
    training_block = pyproject.split("training = [", 1)[1].split("]", 1)[0]
    assert expected in llm_block
    assert expected in training_block
