#!/usr/bin/env python3
"""Run Chappie's supported offline workflow validation and print a receipt."""

from __future__ import annotations

import json
from pathlib import Path
import os
import re
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
VALID_WORKFLOW = re.compile(r"^\[Workflow\] ([^:]+): valid$")


def main() -> int:
    started = time.perf_counter()
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "run_chappie.py"),
            "--mode",
            "workflow",
            "--workflow-validate-only",
            "--no-run-settings",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    workflows = [
        match.group(1)
        for line in result.stdout.splitlines()
        if (match := VALID_WORKFLOW.match(line.strip()))
    ]
    passed = result.returncode == 0 and bool(workflows)
    receipt = {
        "demo": "chappie-offline-workflow-validation",
        "status": "PASS" if passed else "FAIL",
        "mode": "workflow-validate-only",
        "validated_workflows": workflows,
        "workflow_count": len(workflows),
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    if not passed and result.stderr.strip():
        print(result.stderr.strip(), file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
