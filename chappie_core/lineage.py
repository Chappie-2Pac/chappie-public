from __future__ import annotations

import hashlib
import json
from typing import Any, Dict


def compute_lineage_id(basis: Dict[str, Any]) -> str:
    """
    Build a deterministic SHA256 hash from dataset basis metadata.
    """
    payload = json.dumps(basis, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
