from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Optional


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(
    level: Optional[str] = None,
    *,
    json_format: bool = False,
    log_file: Optional[str] = None,
) -> None:
    """
    Configure root logging with optional JSON output.
    """
    if level is None:
        level = os.getenv("CHAPPIE_LOG_LEVEL", "INFO")

    level_name = str(level).upper()
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)

    root.setLevel(level_name)

    handler: logging.Handler
    if log_file:
        handler = logging.FileHandler(log_file)
    else:
        handler = logging.StreamHandler(sys.stdout)

    if json_format:
        formatter = JsonFormatter()
    else:
        formatter = logging.Formatter("[%(levelname)s] %(name)s: %(message)s")

    handler.setLevel(level_name)
    handler.setFormatter(formatter)
    root.addHandler(handler)
