#!/usr/bin/env python3
"""
Dataset explorer: summarize coverage/quality/eval/lineage for pipeline runs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List

# Direct execution puts ``scripts/`` on sys.path, not the repository root.
# Make the documented ``python scripts/dataset_explorer.py`` entrypoint work
# without requiring callers to set PYTHONPATH manually.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.dataset_explorer import (
    PIPELINES_ROOT,
    render_summaries,
    resolve_workspaces,
    summarize_workspaces,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize pipeline datasets.")
    parser.add_argument("--run-id", action="append", help="Pipeline run id.")
    parser.add_argument("--workspace", action="append", help="Pipeline workspace path.")
    parser.add_argument(
        "--latest",
        type=int,
        default=0,
        help="Use N latest pipeline runs when no run id/workspace is provided.",
    )
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    parser.add_argument("--out", help="Write output to file.")
    args = parser.parse_args()

    workspaces = resolve_workspaces(
        run_ids=args.run_id,
        workspaces=args.workspace,
        latest=args.latest,
        root=PIPELINES_ROOT,
    )
    if not workspaces:
        raise SystemExit("Provide --run-id/--workspace or --latest.")

    summaries = summarize_workspaces(workspaces)
    if args.json:
        payload = summaries[0] if len(summaries) == 1 else summaries
        text = json.dumps(payload, ensure_ascii=True, indent=2)
    else:
        text = render_summaries(summaries)

    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
        print(f"[DatasetExplorer] Wrote {out_path}")
    else:
        print(text)


if __name__ == "__main__":
    main()
