#!/usr/bin/env python3
"""Generate the public source inventory for a tagged Chappie release.

The inventory is deliberately limited to files tracked by the public Git
repository. Runtime data, model weights, caches, credentials, and local state
are therefore never copied into or enumerated by this manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Iterable


MANIFEST_NAMES = {"PUBLIC_RELEASE_MANIFEST.json", "PUBLIC_RELEASE_MANIFEST.md"}
SOURCE_COMMIT_RE = re.compile(r"^[0-9a-fA-F]{40}$")


def _git_files(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    return sorted(
        path.decode("utf-8")
        for path in result.stdout.split(b"\0")
        if path and path.decode("utf-8") not in MANIFEST_NAMES
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_inventory(root: Path, paths: Iterable[str] | None = None) -> dict[str, str]:
    root = root.resolve()
    selected = list(paths) if paths is not None else _git_files(root)
    inventory: dict[str, str] = {}
    for relative in selected:
        if relative in MANIFEST_NAMES:
            continue
        path = (root / relative).resolve()
        if root not in path.parents and path != root:
            raise ValueError(f"Tracked path escapes repository root: {relative}")
        if not path.is_file():
            raise FileNotFoundError(f"Tracked public file is missing: {relative}")
        inventory[relative] = _sha256(path)
    return dict(sorted(inventory.items()))


def _validate_source_commit(root: Path, source_commit: str) -> None:
    if not SOURCE_COMMIT_RE.fullmatch(source_commit):
        raise ValueError("--source-commit must be a full 40-character Git commit SHA")
    subprocess.run(
        ["git", "cat-file", "-e", f"{source_commit}^{{commit}}"],
        cwd=root,
        check=True,
        stdout=subprocess.DEVNULL,
    )


def write_manifests(
    root: Path,
    *,
    release_version: str,
    source_commit: str,
) -> tuple[Path, Path]:
    root = root.resolve()
    _validate_source_commit(root, source_commit)
    inventory = build_inventory(root)
    payload = {
        "release_version": release_version,
        "source_ref": "public-release",
        "source_commit": source_commit.lower(),
        "source_only": True,
        "included_file_count": len(inventory),
        "excluded_file_policy": (
            "runtime data, model weights, caches, credentials, and local state "
            "are omitted; excluded paths are not enumerated"
        ),
        "sha256": inventory,
    }
    json_path = root / "PUBLIC_RELEASE_MANIFEST.json"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    markdown_path = root / "PUBLIC_RELEASE_MANIFEST.md"
    markdown_path.write_text(
        "\n".join(
            [
                "# Chappie Public Release Manifest",
                "",
                f"- Release version: `{release_version}`",
                f"- Source commit: `{source_commit.lower()}`",
                f"- Included source files: `{len(inventory)}`",
                "- Excluded file policy: runtime data, model weights, caches, credentials, and local state are omitted; excluded paths are not enumerated.",
                "",
                "The JSON manifest contains the complete SHA-256 inventory of the public source files. The generated manifests are not part of that inventory.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return json_path, markdown_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-version", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    write_manifests(
        args.root,
        release_version=args.release_version,
        source_commit=args.source_commit,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
