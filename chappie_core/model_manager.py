from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import urllib.request

from chappie_core.config import ChappieConfig


DEFAULT_MODEL_DIR = Path("storage") / "models"


@dataclass
class ModelDownloadSpec:
    model_id: Optional[str] = None
    model_file: Optional[str] = None
    url: Optional[str] = None
    destination: Optional[Path] = None


def ensure_model_dir(path: Optional[Path] = None) -> Path:
    root = path or DEFAULT_MODEL_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_model_path(config: ChappieConfig) -> Optional[Path]:
    if config.llm.model_path:
        return Path(config.llm.model_path)
    return None


def download_model(spec: ModelDownloadSpec) -> Path:
    if spec.url:
        return download_from_url(spec.url, spec.destination)

    if not spec.model_id or not spec.model_file:
        raise ValueError("model_id and model_file are required for HF downloads.")

    return download_from_hf(spec.model_id, spec.model_file, spec.destination)


def download_from_hf(model_id: str, model_file: str, destination: Optional[Path]) -> Path:
    try:
        from huggingface_hub import hf_hub_download
    except Exception as exc:
        raise RuntimeError(
            "huggingface_hub is required for HF downloads. Install with: pip install .[llm]"
        ) from exc

    dest_dir = ensure_model_dir(destination)
    path = hf_hub_download(
        repo_id=model_id,
        filename=model_file,
        local_dir=dest_dir,
        local_dir_use_symlinks=False,
    )
    return Path(path)


def download_from_url(url: str, destination: Optional[Path]) -> Path:
    dest_dir = ensure_model_dir(destination)
    filename = url.split("/")[-1] or "model.bin"
    target = dest_dir / filename

    urllib.request.urlretrieve(url, target)
    return target
