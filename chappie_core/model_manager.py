from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import os
import urllib.request

from chappie_core.config import ChappieConfig
from chappie_core.network_policy import NetworkPolicy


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


def download_model(spec: ModelDownloadSpec, *, policy: Optional[NetworkPolicy] = None) -> Path:
    if spec.url:
        return download_from_url(spec.url, spec.destination, policy=policy)

    if not spec.model_id or not spec.model_file:
        raise ValueError("model_id and model_file are required for HF downloads.")

    return download_from_hf(spec.model_id, spec.model_file, spec.destination, policy=policy)


def download_from_hf(
    model_id: str,
    model_file: str,
    destination: Optional[Path],
    *,
    policy: Optional[NetworkPolicy] = None,
) -> Path:
    try:
        from huggingface_hub import hf_hub_download
    except Exception as exc:
        raise RuntimeError(
            "huggingface_hub is required for HF downloads. Install with: pip install .[llm]"
        ) from exc

    _check_policy(policy, _resolve_hf_endpoint(), context="model_download_hf")
    dest_dir = ensure_model_dir(destination)
    path = hf_hub_download(
        repo_id=model_id,
        filename=model_file,
        local_dir=dest_dir,
        local_dir_use_symlinks=False,
    )
    return Path(path)


def download_from_url(
    url: str,
    destination: Optional[Path],
    *,
    policy: Optional[NetworkPolicy] = None,
) -> Path:
    dest_dir = ensure_model_dir(destination)
    filename = url.split("/")[-1] or "model.bin"
    target = dest_dir / filename

    safe_url = _check_policy(policy, url, context="model_download_url")
    urllib.request.urlretrieve(safe_url, target)
    return target


def _resolve_hf_endpoint() -> str:
    return str(
        os.environ.get("HF_ENDPOINT")
        or os.environ.get("HUGGINGFACE_HUB_ENDPOINT")
        or os.environ.get("HUGGINGFACE_HUB_BASE_URL")
        or "https://huggingface.co"
    )


def _check_policy(
    policy: Optional[NetworkPolicy],
    url: str,
    *,
    context: str,
) -> str:
    if not policy:
        return url
    safe_url, reason = policy.check_url(url, context=context, action="network.download")
    if not safe_url:
        raise ValueError(f"Blocked by network policy: {reason}")
    return safe_url
