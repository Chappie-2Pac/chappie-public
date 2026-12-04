from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from chappie_core.network_policy import NetworkPolicy


@dataclass
class ConnectorResult:
    connector: str
    status: str
    message: str = ""
    data: Dict[str, Any] = field(default_factory=dict)


class ConnectorBase(ABC):
    name: str = "connector"
    description: str = ""
    requires_network: bool = False

    def __init__(
        self,
        *,
        settings: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
        network_policy: Optional[NetworkPolicy] = None,
    ) -> None:
        self.settings = settings or {}
        self.config = config or {}
        self.network_policy = network_policy

    def guard_url(self, url: str, *, context: str, action: str = "network.request") -> str:
        if self.network_policy is None:
            raise RuntimeError("Network policy is required for connector network access.")
        safe_url, reason = self.network_policy.check_url(url, context=context, action=action)
        if not safe_url:
            raise RuntimeError(f"Network policy blocked {context}: {reason}")
        return safe_url

    @abstractmethod
    def run(self, *, dry_run: bool, **kwargs: Any) -> ConnectorResult:
        raise NotImplementedError
