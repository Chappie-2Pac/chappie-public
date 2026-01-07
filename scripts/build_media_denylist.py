#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.media_validator import build_media_denylist


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check media files and build a denylist")
    parser.add_argument(
        "--allowlist",
        required=True,
        help="Allowlist file with one path per line",
    )
    parser.add_argument(
        "--output",
        default="denylist_auto.txt",
        help="Denylist file to write (default: denylist_auto.txt)",
    )
    parser.add_argument(
        "--ffprobe",
        default="ffprobe",
        help="ffprobe binary (default: ffprobe)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=20.0,
        help="ffprobe timeout per file in seconds",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    allowlist_file = Path(args.allowlist).expanduser()
    output_path = Path(args.output).expanduser()
    invalid = build_media_denylist(
        allowlist_file=allowlist_file,
        output_path=output_path,
        ffprobe_binary=args.ffprobe,
        timeout_seconds=args.timeout,
    )
    if invalid:
        print(f"[denylist] Recorded {len(invalid)} invalid files in {output_path}")
        for path_str, reason in invalid:
            print(f"- {path_str}: {reason}")
    else:
        print("[denylist] No invalid files detected.")


if __name__ == "__main__":
    main()
