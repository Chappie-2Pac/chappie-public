from __future__ import annotations

from typing import Dict, List, Type

from chappie_core.connectors.base import ConnectorBase


class ConnectorRegistry:
    def __init__(self) -> None:
        self._registry: Dict[str, Type[ConnectorBase]] = {}

    def register(self, connector_cls: Type[ConnectorBase]) -> Type[ConnectorBase]:
        name = str(connector_cls.name or "").strip().lower()
        if not name:
            raise ValueError("Connector must define a name.")
        self._registry[name] = connector_cls
        return connector_cls

    def get(self, name: str) -> Type[ConnectorBase]:
        key = str(name or "").strip().lower()
        if key not in self._registry:
            raise KeyError(f"Unknown connector: {name}")
        return self._registry[key]

    def list(self) -> List[Type[ConnectorBase]]:
        return [self._registry[key] for key in sorted(self._registry.keys())]


REGISTRY = ConnectorRegistry()


def register_connector(connector_cls: Type[ConnectorBase]) -> Type[ConnectorBase]:
    return REGISTRY.register(connector_cls)
