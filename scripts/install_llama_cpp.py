#!/usr/bin/env python3
"""Install a pinned llama.cpp CLI bundle and optionally its Python binding.

The default is the tested CPU x86_64 Linux bundle from release ``b12400``.
CUDA builds are selectable but remain subject to the host's glibc, libstdc++,
driver, and CUDA-runtime compatibility. The installer never silently falls
back from a requested CUDA bundle to CPU.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import posixpath
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Final


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RELEASE: Final = "b12400"
PINNED_ASSETS: dict[tuple[str, str], tuple[str, str]] = {
    (
        "b12400",
        "cpu",
    ): (
        "https://github.com/ggml-org/llama.cpp/releases/download/b12400/llama-b12400-bin-ubuntu-x64.tar.gz",
        "2fc619d367f6a6bed8a0d2436c25d33eab1b60167ccef4906147d7d3a6ad3020",
    ),
    (
        "b12400",
        "cuda",
    ): (
        "https://github.com/ggml-org/llama.cpp/releases/download/b12400/llama-b12400-bin-ubuntu-cuda-12.8-x64.tar.gz",
        "a9d80a299d3284b04e9ab758845477fa879378c035cea993ab7f826ef3aebb9e",
    ),
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default=DEFAULT_RELEASE)
    parser.add_argument("--variant", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument(
        "--asset-url",
        help="Explicit tar.gz URL or file:// URL; required for non-pinned platforms/releases.",
    )
    parser.add_argument("--sha256", help="Expected SHA256 for --asset-url")
    parser.add_argument(
        "--output-dir",
        default=str(ROOT / ".venv" / "bin"),
        help="Directory receiving the versioned llama-cpp bundle and launcher links",
    )
    parser.add_argument("--force", action="store_true", help="Replace an existing versioned bundle")
    parser.add_argument("--python-binding", action="store_true", help="Install the llama-cpp-python extra")
    parser.add_argument("--python", dest="python_executable", default=sys.executable)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def _asset(args: argparse.Namespace) -> tuple[str, str]:
    if args.asset_url:
        if not args.sha256:
            raise SystemExit("--sha256 is required with --asset-url for a verified install.")
        return args.asset_url, args.sha256.lower()
    key = (args.release, args.variant)
    try:
        return PINNED_ASSETS[key]
    except KeyError as exc:
        raise SystemExit(
            f"No pinned asset for release={args.release!r}, variant={args.variant!r}; "
            "provide --asset-url and --sha256."
        ) from exc


def _download(url: str, destination: Path) -> None:
    with urllib.request.urlopen(url, timeout=120) as response, destination.open("wb") as handle:
        shutil.copyfileobj(response, handle)


def _verify(path: Path, expected: str) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest.lower() != expected.lower():
        raise RuntimeError(f"SHA256 mismatch for {path.name}: got {digest}, expected {expected}")


def _archive_name(value: str, *, label: str) -> str:
    """Normalize a tar member name without allowing traversal."""

    raw = str(value or "")
    if not raw or "\x00" in raw or raw.startswith("/"):
        raise RuntimeError(f"Unsafe archive {label}: {value!r}")
    normalized = posixpath.normpath(raw)
    if normalized in {"", ".", ".."} or normalized.startswith("../"):
        raise RuntimeError(f"Unsafe archive {label}: {value!r}")
    return normalized


def _archive_link_target(member_name: str, linkname: str, *, hardlink: bool) -> str:
    """Return a normalized in-archive target for a symlink or hardlink."""

    if not linkname or "\x00" in linkname or linkname.startswith("/"):
        raise RuntimeError(f"Unsafe archive link: {member_name} -> {linkname!r}")
    if hardlink:
        return _archive_name(linkname, label=f"hardlink target for {member_name}")
    return _archive_name(
        posixpath.join(posixpath.dirname(member_name), linkname),
        label=f"link target for {member_name}",
    )


def _resolve_archive_path(
    path: str,
    members: dict[str, tarfile.TarInfo],
    seen: tuple[str, ...] = (),
) -> str:
    """Resolve archive symlink components while keeping the result in-root."""

    normalized = _archive_name(path, label="path")
    parts = normalized.split("/")
    for index in range(1, len(parts) + 1):
        prefix = "/".join(parts[:index])
        member = members.get(prefix)
        if member is None or not member.issym():
            continue
        if prefix in seen:
            chain = " -> ".join((*seen, prefix))
            raise RuntimeError(f"Cyclic archive link: {chain}")
        target = _archive_link_target(prefix, member.linkname, hardlink=False)
        suffix = "/".join(parts[index:])
        combined = target if not suffix else posixpath.join(target, suffix)
        return _resolve_archive_path(combined, members, (*seen, prefix))
    return normalized


def _safe_extract(archive: Path, destination: Path) -> None:
    with tarfile.open(archive, "r:gz") as handle:
        root = destination.resolve()
        members = handle.getmembers()
        normalized_members: dict[str, tarfile.TarInfo] = {}
        for member in members:
            name = _archive_name(member.name, label="member")
            if name in normalized_members:
                raise RuntimeError(f"Duplicate archive member: {member.name}")
            if not (member.isdir() or member.isfile() or member.issym() or member.islnk()):
                raise RuntimeError(f"Unsupported archive member type: {member.name}")
            member.name = name
            normalized_members[name] = member

        for member in members:
            resolved = _resolve_archive_path(member.name, normalized_members)
            target = (destination / resolved).resolve()
            if target != root and root not in target.parents:
                raise RuntimeError(f"Unsafe archive member: {member.name}")
            if member.issym():
                _archive_link_target(member.name, member.linkname, hardlink=False)
            elif member.islnk():
                link_target = _archive_link_target(member.name, member.linkname, hardlink=True)
                resolved_link = _resolve_archive_path(link_target, normalized_members)
                link_path = (destination / resolved_link).resolve()
                if link_path != root and root not in link_path.parents:
                    raise RuntimeError(f"Unsafe archive hardlink: {member.name}")
        handle.extractall(destination, members=members)


def _install_bundle(archive: Path, *, output_dir: Path, release: str, variant: str, force: bool) -> Path:
    bundle_name = f"llama-cpp-{release}-{variant}"
    bundle_dir = output_dir / bundle_name
    if bundle_dir.exists():
        if not force:
            raise FileExistsError(f"Bundle already exists: {bundle_dir} (use --force to replace it)")
        shutil.rmtree(bundle_dir)
    with tempfile.TemporaryDirectory(prefix="chappie-llama-extract-") as temp_dir:
        extracted = Path(temp_dir)
        _safe_extract(archive, extracted)
        roots = [path for path in extracted.iterdir() if path.is_dir()]
        if len(roots) != 1:
            raise RuntimeError("Expected exactly one top-level llama.cpp bundle directory.")
        shutil.copytree(roots[0], bundle_dir)

    for name in ("llama-cli", "llama-server"):
        source = bundle_dir / name
        if not source.is_file():
            raise RuntimeError(f"Bundle is missing required executable: {source}")
        link = output_dir / name
        if link.exists() or link.is_symlink():
            if not force:
                raise FileExistsError(f"Launcher already exists: {link} (use --force to replace it)")
            link.unlink()
        link.symlink_to(source)
    return bundle_dir


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if platform.system() != "Linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
        if not args.asset_url:
            raise SystemExit("The pinned default is Linux x86_64; provide a platform-specific --asset-url.")
    url, expected_sha256 = _asset(args)
    output_dir = Path(args.output_dir).expanduser().resolve()
    plan = {
        "release": args.release,
        "variant": args.variant,
        "asset_url": url,
        "sha256": expected_sha256,
        "output_dir": str(output_dir),
        "python_binding": bool(args.python_binding),
    }
    print("[llama.cpp] " + " ".join(f"{key}={value}" for key, value in plan.items()))
    if args.dry_run:
        return 0

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="chappie-llama-download-") as temp_dir:
        archive = Path(temp_dir) / "llama.cpp.tar.gz"
        _download(url, archive)
        _verify(archive, expected_sha256)
        bundle = _install_bundle(
            archive,
            output_dir=output_dir,
            release=args.release,
            variant=args.variant,
            force=args.force,
        )

    version = subprocess.run(
        [str(bundle / "llama-cli"), "--version"],
        check=False,
        capture_output=True,
        text=True,
    )
    if version.returncode != 0:
        raise RuntimeError(version.stderr.strip() or "Installed llama-cli failed --version")
    print((version.stdout or version.stderr).strip().splitlines()[0])

    if args.python_binding:
        command = [args.python_executable, "-m", "pip", "install", f"{ROOT}[llama]"]
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode != 0:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
