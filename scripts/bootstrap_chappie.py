#!/usr/bin/env python3
"""
Bootstrap Chappie: install system deps, create venv, install pip deps.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VENV = ROOT / ".venv"
RUST_CRATES = (
    ROOT / "rust_tools" / "chappie_chunk_engine",
    ROOT / "rust_tools" / "chappie_dedup_engine",
)
MIN_RUST_VERSION = (1, 75, 0)
GIB = 1024 ** 3
MIN_FREE_SPACE_BYTES = 3 * GIB
EXTRA_MIN_FREE_SPACE_BYTES = {
    "runtime": 3 * GIB,
    "llm": 10 * GIB,
    "training": 12 * GIB,
    "llama": 2 * GIB,
    "speech": 3 * GIB,
    "dev": 1 * GIB,
}
_BOOTSTRAP_OPTIONS = {
    "--venv",
    "--skip-system",
    "--skip-pip",
    "--skip-update",
    "--no-sudo",
    "--pip-args",
    "--pip-extra",
    "--skip-rust",
    "--allow-low-disk",
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    normalized_argv: list[str] = []
    index = 0
    while index < len(raw_argv):
        token = raw_argv[index]
        if token == "--pip-args" and index + 1 < len(raw_argv):
            # argparse treats a value beginning with ``--`` as another option.
            # Normalize the documented quoted form before parsing it.
            value = raw_argv[index + 1]
            option_name = value.split("=", 1)[0]
            if not (value.startswith("--") and option_name in _BOOTSTRAP_OPTIONS):
                normalized_argv.append(f"--pip-args={value}")
                index += 2
                continue
        normalized_argv.append(token)
        index += 1

    parser = argparse.ArgumentParser(description="Bootstrap Chappie environment.")
    parser.add_argument(
        "--venv",
        default=str(DEFAULT_VENV),
        help="Virtualenv path (default: .venv)",
    )
    parser.add_argument(
        "--skip-system",
        action="store_true",
        help="Skip system dependency installation",
    )
    parser.add_argument(
        "--skip-pip",
        action="store_true",
        help="Skip pip dependency installation",
    )
    parser.add_argument(
        "--skip-update",
        action="store_true",
        help="Skip apt update in system installer",
    )
    parser.add_argument(
        "--no-sudo",
        action="store_true",
        help="Do not use sudo for system installs",
    )
    parser.add_argument(
        "--pip-args",
        default="",
        help="Extra args for pip install (quoted)",
    )
    parser.add_argument(
        "--pip-extra",
        action="append",
        choices=["runtime", "llm", "llama", "speech", "training", "dev"],
        help="Install an additional project extra after requirements (repeatable)",
    )
    parser.add_argument(
        "--skip-rust",
        action="store_true",
        help="Do not fetch/build the default Rust chunk and dedup engines",
    )
    parser.add_argument(
        "--allow-low-disk",
        action="store_true",
        help="Override the conservative free-space preflight (may exhaust the filesystem)",
    )
    args = parser.parse_args(normalized_argv)
    try:
        shlex.split(args.pip_args)
    except ValueError as exc:
        parser.error(f"--pip-args has invalid shell quoting: {exc}")
    return args


def _run(cmd: list[str], *, cwd: Path) -> int:
    print(">> " + " ".join(cmd))
    return subprocess.run(cmd, cwd=str(cwd), check=False).returncode


def _normalize_pip_args(raw: str) -> list[str]:
    """Return pip arguments with cache growth disabled unless explicitly overridden."""

    parsed = shlex.split(raw) if raw else []
    has_cache_policy = any(
        argument == "--no-cache-dir"
        or argument == "--cache-dir"
        or argument.startswith("--cache-dir=")
        for argument in parsed
    )
    return parsed if has_cache_policy else ["--no-cache-dir", *parsed]


def _required_free_space_bytes(extras: list[str] | tuple[str, ...]) -> int:
    required = MIN_FREE_SPACE_BYTES
    for extra in dict.fromkeys(extras):
        required = max(required, EXTRA_MIN_FREE_SPACE_BYTES.get(extra, MIN_FREE_SPACE_BYTES))
    return required


def _existing_filesystem_path(path: Path) -> Path:
    candidate = path
    while not candidate.exists() and candidate != candidate.parent:
        candidate = candidate.parent
    return candidate


def _free_space_error(
    venv_path: Path,
    extras: list[str] | tuple[str, ...],
    *,
    usage_fn=None,
) -> str | None:
    """Describe insufficient target/tmp space, or return ``None`` when safe."""

    required = _required_free_space_bytes(extras)
    if usage_fn is None:
        usage_fn = shutil.disk_usage
    checks = {
        "venv filesystem": _existing_filesystem_path(venv_path),
        "temporary filesystem": _existing_filesystem_path(Path(tempfile.gettempdir())),
    }
    failures: list[str] = []
    for label, path in checks.items():
        try:
            free = int(usage_fn(path).free)
        except OSError as exc:
            failures.append(f"{label} ({path}): free-space check failed: {exc}")
            continue
        if free < required:
            failures.append(
                f"{label} ({path}): {free / GIB:.1f} GiB free, "
                f"{required / GIB:.1f} GiB required"
            )
    if not failures:
        return None
    extras_text = ", ".join(dict.fromkeys(extras)) or "base runtime"
    return (
        "Insufficient free disk space for Chappie bootstrap "
        f"({extras_text}). " + "; ".join(failures)
    )


def _venv_python(path: Path) -> Path:
    if os.name == "nt":
        return path / "Scripts" / "python.exe"
    return path / "bin" / "python"


def _resolve_tool(name: str, venv_path: Path) -> str | None:
    candidates = [
        str(venv_path / ("Scripts" if os.name == "nt" else "bin") / name),
        str(ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin") / name),
        str(Path.home() / ".cargo" / "bin" / name),
        shutil.which(name),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def _tool_version(path: str) -> tuple[int, int, int] | None:
    result = subprocess.run(
        [path, "--version"],
        cwd=str(ROOT),
        check=False,
        capture_output=True,
        text=True,
    )
    text = (result.stdout or "") + "\n" + (result.stderr or "")
    match = re.search(r"\b(\d+)\.(\d+)(?:\.(\d+))?\b", text)
    if result.returncode != 0 or not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3) or 0)


def _check_rust_toolchain(cargo: str, rustc: str) -> bool:
    versions = {
        "cargo": _tool_version(cargo),
        "rustc": _tool_version(rustc),
    }
    for name, version in versions.items():
        if version is None:
            sys.stderr.write(f"Could not determine {name} version: {name}\n")
            return False
        if version < MIN_RUST_VERSION:
            required = ".".join(str(part) for part in MIN_RUST_VERSION)
            found = ".".join(str(part) for part in version)
            sys.stderr.write(
                f"{name} {found} is too old for the locked Rust engines; "
                f"Rust/Cargo >= {required} is required. Install a newer stable "
                "toolchain (rustup is supported) or use --skip-rust explicitly.\n"
            )
            return False
    return True


def _prepare_rust_tools(venv_path: Path) -> int:
    cargo = _resolve_tool("cargo", venv_path)
    rustc = _resolve_tool("rustc", venv_path)
    if not cargo or not rustc:
        sys.stderr.write(
            "Rust bootstrap requires both cargo and rustc. The system dependency "
            "installer normally provides them; use --skip-rust only when the "
            "Python engines are intentionally selected.\n"
        )
        return 1
    if not _check_rust_toolchain(cargo, rustc):
        return 1
    for crate in RUST_CRATES:
        if not (crate / "Cargo.toml").is_file():
            sys.stderr.write(f"Rust crate is missing: {crate}\n")
            return 1
        print(f"Preparing Rust engine: {crate}")
        rc = _run([cargo, "fetch", "--locked"], cwd=crate)
        if rc != 0:
            return rc
        rc = _run([cargo, "build", "--release", "--locked", "--offline"], cwd=crate)
        if rc != 0:
            return rc
    return 0


def _venv_needs_repair(path: Path) -> bool:
    """Detect a virtualenv copied from another absolute filesystem path."""

    expected = str(path.expanduser().resolve())
    if os.name == "nt":
        markers = [path / "Scripts" / "activate.bat", path / "Scripts" / "activate.ps1"]
    else:
        markers = [
            path / "bin" / "activate",
            path / "bin" / "activate.csh",
            path / "bin" / "activate.fish",
            path / "bin" / "pip",
            path / "bin" / "pip3",
        ]
    for marker in markers:
        if not marker.is_file():
            continue
        try:
            content = marker.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if expected not in content:
            return True
    return False


def _extract_venv_roots(content: bytes) -> set[str]:
    """Find absolute virtualenv roots embedded in generated scripts."""

    patterns = (
        rb'(?m)^\s*(?:export\s+)?VIRTUAL_ENV="([^"\r\n]+)"',
        rb'(?m)^\s*(?:export\s+)?VIRTUAL_ENV=([^ \t\r\n;]+)',
        rb'(?m)^@?set\s+"VIRTUAL_ENV=([^"\r\n]+)"',
        rb'(?m)^setenv VIRTUAL_ENV "([^"\r\n]+)"',
        rb'(?m)^set -gx VIRTUAL_ENV "([^"\r\n]+)"',
        rb'(?m)^\$env:VIRTUAL_ENV\s*=\s*"([^"\r\n]+)"',
        rb'(?m)^#!([^ \t\r\n]+?)/(?:bin|Scripts)/python[0-9.]*\s*$',
    )
    roots: set[str] = set()
    for pattern in patterns:
        for match in re.finditer(pattern, content):
            raw_root = match.group(1).decode("utf-8", errors="ignore")
            if raw_root.startswith(("/", "\\\\")) or re.match(r"^[A-Za-z]:[\\/]", raw_root):
                roots.add(raw_root)
    return roots


def _repair_venv_scripts(path: Path) -> int:
    """Rewrite generated scripts after a virtualenv was moved on disk."""

    expected = str(path.expanduser().resolve())
    script_dir = path / ("Scripts" if os.name == "nt" else "bin")
    if not script_dir.is_dir():
        return 0

    activation_names = {
        "activate",
        "activate.bat",
        "activate.csh",
        "activate.fish",
        "activate.ps1",
    }
    files = [entry for entry in script_dir.iterdir() if entry.is_file() and not entry.is_symlink()]
    stale_roots: set[str] = set()
    contents: dict[Path, bytes] = {}
    read_failures: list[str] = []
    for entry in files:
        try:
            content = entry.read_bytes()
        except OSError as exc:
            read_failures.append(f"{entry}: {exc}")
            continue
        if b"\x00" in content[:4096]:
            continue
        contents[entry] = content
        if entry.name.lower() in activation_names:
            scan_content = content
        else:
            scan_content = b"".join(content.splitlines(keepends=True)[:1])
        stale_roots.update(_extract_venv_roots(scan_content))

    if read_failures:
        sys.stderr.write("Unable to inspect virtualenv scripts:\n")
        for failure in read_failures:
            sys.stderr.write(f"  {failure}\n")
        return -1

    stale_roots.discard(expected)
    if not stale_roots:
        return 0

    repaired = 0
    for entry, content in contents.items():
        if entry.name.lower() in activation_names:
            updated = content
            for stale_root in stale_roots:
                updated = updated.replace(stale_root.encode("utf-8"), expected.encode("utf-8"))
        else:
            lines = content.splitlines(keepends=True)
            if not lines or not lines[0].startswith(b"#!"):
                continue
            first_line = lines[0]
            for stale_root in stale_roots:
                first_line = first_line.replace(
                    stale_root.encode("utf-8"), expected.encode("utf-8")
                )
            updated = first_line + b"".join(lines[1:])
        if updated == content:
            continue
        try:
            entry.write_bytes(updated)
        except OSError as exc:
            sys.stderr.write(f"Unable to repair virtualenv script {entry}: {exc}\n")
            return -1
        repaired += 1
    if repaired:
        print(f"Repaired {repaired} relocated virtualenv scripts in {script_dir}")
    return repaired


def main() -> int:
    args = parse_args()
    extras = list(dict.fromkeys(args.pip_extra or []))
    space_extras = [] if args.skip_pip else extras
    venv_path = Path(args.venv).expanduser()
    if not venv_path.is_absolute():
        venv_path = (Path.cwd() / venv_path).resolve()
    else:
        venv_path = venv_path.resolve()
    # A caller that explicitly skips every potentially large installation step
    # only asks us to create/repair the venv.  Do not reject that lightweight
    # operation because the conservative package-install budget is unavailable;
    # the actual venv operation still reports its own filesystem errors.
    needs_disk_preflight = not (args.skip_system and args.skip_pip and args.skip_rust)
    space_error = (
        _free_space_error(venv_path, space_extras) if needs_disk_preflight else None
    )
    if space_error:
        if args.allow_low_disk:
            print(
                f"WARNING: {space_error}; continuing because --allow-low-disk was set",
                file=sys.stderr,
            )
        else:
            sys.stderr.write(
                f"{space_error}. Free space or pass --allow-low-disk explicitly.\n"
            )
            return 2
    if not args.skip_system:
        cmd = [sys.executable, str(ROOT / "scripts" / "install_system_deps.py")]
        if args.skip_update:
            cmd.append("--skip-update")
        if args.no_sudo:
            cmd.append("--no-sudo")
        rc = _run(cmd, cwd=ROOT)
        if rc != 0:
            return rc

    if not venv_path.exists():
        rc = _run([sys.executable, "-m", "venv", str(venv_path)], cwd=ROOT)
        if rc != 0:
            return rc
    elif _venv_needs_repair(venv_path):
        print(f"Repairing relocated virtual environment: {venv_path}")
        rc = _run(
            [sys.executable, "-m", "venv", "--upgrade", str(venv_path)],
            cwd=ROOT,
        )
        if rc != 0:
            return rc

    venv_python = _venv_python(venv_path)
    if not venv_python.exists():
        sys.stderr.write(f"Venv python not found: {venv_python}\n")
        return 1

    if _repair_venv_scripts(venv_path) < 0:
        return 1

    if not args.skip_rust:
        rc = _prepare_rust_tools(venv_path)
        if rc != 0:
            return rc

    if args.skip_pip:
        print(f"Pip installation skipped; virtual environment ready: {venv_path}")
        return 0

    pip_args = _normalize_pip_args(args.pip_args)
    rc = _run(
        [str(venv_python), "-m", "pip", "install", "--upgrade", "pip"] + pip_args,
        cwd=ROOT,
    )
    if rc != 0:
        return rc

    rc = _run(
        [str(venv_python), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")]
        + pip_args,
        cwd=ROOT,
    )
    if rc != 0:
        return rc

    extras_arg = ",".join(extras)
    if extras_arg:
        rc = _run(
            [str(venv_python), "-m", "pip", "install", f"{ROOT}[{extras_arg}]"] + pip_args,
            cwd=ROOT,
        )
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
