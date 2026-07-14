from __future__ import annotations

from typing import Any, Dict

from chappie_core.connectors.base import ConnectorBase, ConnectorResult
from chappie_core.connectors.registry import register_connector
from chappie_core.connectors.web_search import _build_fetch_command


@register_connector
class TorrentConnector(ConnectorBase):
    name = "torrent"
    description = "Search/queue torrents via qBittorrent (wrapper around chappie_fetch)."
    requires_network = True

    def run(self, *, dry_run: bool, **kwargs: Any) -> ConnectorResult:
        defaults: Dict[str, Any] = {
            "search_provider": "qbittorrent",
            "allow_torrents": True,
            "download": True,
        }
        cmd = _build_fetch_command(self.config, defaults=defaults)
        if dry_run:
            return ConnectorResult(
                connector=self.name,
                status="dry_run",
                message="dry_run",
                data={"command": " ".join(cmd)},
            )
        import subprocess
        result = subprocess.run(cmd, check=False)
        return ConnectorResult(
            connector=self.name,
            status="ok" if result.returncode == 0 else "error",
            message=f"exit_code={result.returncode}",
            data={"command": " ".join(cmd)},
        )
