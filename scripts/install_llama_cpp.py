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
        help=(
            "Directory receiving the versioned llama-cpp bundle and launcher links "
            "(defaults to the selected/active virtual environment)"
        ),
    )
    parser.add_argument("--force", action="store_true", help="Replace an existing versioned bundle")
    parser.add_argument("--python-binding", action="store_true", help="Install the llama-cpp-python extra")
    parser.add_argument("--python", dest="python_executable", default=sys.executable)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def _default_output_dir(python_executable: str) -> Path:
    """Choose the bin directory belonging to the selected Python environment."""

    active_venv = os.environ.get("VIRTUAL_ENV", "").strip()
    if active_venv:
        return Path(active_venv).expanduser() / ("Scripts" if os.name == "nt" else "bin")

    executable = Path(str(python_executable or "")).expanduser()
    if executable.parent.name.lower() in {"bin", "scripts"}:
        return executable.parent
    return ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin")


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
        # Python 3.12+ exposes the safe data filter. Keep the explicit
        # member validation above for older supported Python versions, where
        # the keyword is not available yet.
        if sys.version_info >= (3, 12):
            handle.extractall(destination, members=members, filter="data")
        else:
            handle.extractall(destination, members=members)


def _path_present(path: Path) -> bool:
    """Return true for normal paths and broken symlinks alike."""

    return path.exists() or path.is_symlink()


def _remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _install_bundle(archive: Path, *, output_dir: Path, release: str, variant: str, force: bool) -> Path:
    bundle_name = f"llama-cpp-{release}-{variant}"
    bundle_dir = output_dir / bundle_name
    launcher_names = ("llama-cli", "llama-server")
    launcher_paths = [output_dir / name for name in launcher_names]
    if _path_present(bundle_dir) and not force:
        raise FileExistsError(f"Bundle already exists: {bundle_dir} (use --force to replace it)")
    for link in launcher_paths:
        if _path_present(link) and not force:
            raise FileExistsError(f"Launcher already exists: {link} (use --force to replace it)")

    # Stage and validate everything before touching an existing installation.
    # The final swap is recoverable if a filesystem operation fails halfway
    # through, so --force cannot destroy a known-good bundle on a bad update.
    with tempfile.TemporaryDirectory(prefix="chappie-llama-extract-", dir=output_dir) as temp_dir:
        temp_root = Path(temp_dir)
        extracted = temp_root / "extracted"
        extracted.mkdir()
        _safe_extract(archive, extracted)
        roots = [path for path in extracted.iterdir() if path.is_dir()]
        if len(roots) != 1:
            raise RuntimeError("Expected exactly one top-level llama.cpp bundle directory.")
        staged_bundle = temp_root / bundle_name
        shutil.copytree(roots[0], staged_bundle)

        for name in launcher_names:
            source = staged_bundle / name
            if not source.is_file() or not os.access(source, os.X_OK):
                raise RuntimeError(f"Bundle is missing required executable: {source}")
        version = subprocess.run(
            [str(staged_bundle / "llama-cli"), "--version"],
            check=False,
            capture_output=True,
            text=True,
        )
        version_text = (version.stdout or version.stderr).strip()
        if version.returncode != 0:
            raise RuntimeError(
                version.stderr.strip() or "Staged llama-cli failed --version"
            )
        if not version_text:
            raise RuntimeError("Staged llama-cli returned no version output")

        backup_root = Path(
            tempfile.mkdtemp(prefix=f".{bundle_name}.backup-", dir=output_dir)
        )
        backup_bundle = backup_root / bundle_name
        backup_links: dict[Path, Path] = {}
        created_links: list[Path] = []
        try:
            if _path_present(bundle_dir):
                os.replace(bundle_dir, backup_bundle)
            os.replace(staged_bundle, bundle_dir)
            for name, link in zip(launcher_names, launcher_paths):
                backup_link = backup_root / name
                if _path_present(link):
                    os.replace(link, backup_link)
                    backup_links[link] = backup_link
                link.symlink_to(bundle_dir / name)
                created_links.append(link)
        except Exception:
            for link in created_links:
                if _path_present(link):
                    _remove_path(link)
            if _path_present(bundle_dir):
                _remove_path(bundle_dir)
            if _path_present(backup_bundle):
                os.replace(backup_bundle, bundle_dir)
            for link, backup_link in backup_links.items():
                if _path_present(backup_link):
                    os.replace(backup_link, link)
            shutil.rmtree(backup_root, ignore_errors=True)
            raise
        else:
            shutil.rmtree(backup_root)
    return bundle_dir


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if platform.system() != "Linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
        if not args.asset_url:
            raise SystemExit("The pinned default is Linux x86_64; provide a platform-specific --asset-url.")
    url, expected_sha256 = _asset(args)
    output_dir = Path(args.output_dir or _default_output_dir(args.python_executable))
    output_dir = output_dir.expanduser().resolve()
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
    version_text = (version.stdout or version.stderr).strip()
    if version.returncode != 0:
        raise RuntimeError(version.stderr.strip() or "Installed llama-cli failed --version")
    if not version_text:
        raise RuntimeError("Installed llama-cli returned no version output")
    print(version_text.splitlines()[0])

    if args.python_binding:
        command = [args.python_executable, "-m", "pip", "install", f"{ROOT}[llama]"]
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode != 0:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
