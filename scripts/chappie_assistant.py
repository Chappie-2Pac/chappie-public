#!/usr/bin/env python3
"""
User-friendly CLI assistant for Chappie workflows.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from interfaces.assistant_cli import main


if __name__ == "__main__":
    main()
