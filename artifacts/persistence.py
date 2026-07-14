import json
from pathlib import Path
from typing import Optional

from artifacts.artifact import Artifact


DEFAULT_ARTIFACT_DIR = Path("storage") / "artifacts"


def save_artifact(artifact: Artifact, root: Optional[Path] = None) -> Path:
    """
    Persist an artifact as JSON to the artifact storage directory.
    """
    root = root or DEFAULT_ARTIFACT_DIR
    root.mkdir(parents=True, exist_ok=True)

    filename = f"{artifact.type}_{artifact.id}.json"
    path = root / filename

    with path.open("w", encoding="utf-8") as handle:
        json.dump(artifact.to_dict(), handle, ensure_ascii=False, indent=2)

    return path
