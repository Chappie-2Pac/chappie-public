from __future__ import annotations

import re
from pathlib import Path

from chappie_core.config import ChappieIdentity
from chappie_core.self_description import get_self_description


ROOT = Path(__file__).resolve().parents[1]


def test_package_and_runtime_versions_are_synchronized() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"$', pyproject, re.MULTILINE)
    assert match is not None
    expected = match.group(1)

    assert ChappieIdentity().system_version == expected
    assert get_self_description()["version"] == expected
