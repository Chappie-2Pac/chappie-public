from __future__ import annotations

import io
import os
import tarfile

import pytest

from scripts import install_llama_cpp


def _bundle_archive(path, *, cli_body: bytes = b"#!/bin/sh\necho llama\n"):
    with tarfile.open(path, "w:gz") as handle:
        for name, body in (
            ("llama-cli", cli_body),
            ("llama-server", b"#!/bin/sh\nexit 0\n"),
        ):
            info = tarfile.TarInfo(f"bundle/{name}")
            info.mode = 0o755
            info.size = len(body)
            handle.addfile(info, io.BytesIO(body))


def test_pinned_llama_asset_is_verified():
    args = install_llama_cpp.parse_args(["--variant", "cpu"])
    url, digest = install_llama_cpp._asset(args)

    assert "b12400" in url
    assert len(digest) == 64


def test_default_output_dir_follows_selected_virtualenv(tmp_path, monkeypatch):
    venv = tmp_path / "custom-venv"
    python = venv / "bin" / "python"
    assert install_llama_cpp._default_output_dir(str(python)) == venv / "bin"

    monkeypatch.setenv("VIRTUAL_ENV", str(tmp_path / "active-venv"))
    assert install_llama_cpp._default_output_dir("/usr/bin/python3") == (
        tmp_path / "active-venv" / "bin"
    )


def test_custom_llama_asset_requires_hash():
    args = install_llama_cpp.parse_args(["--asset-url", "file:///tmp/llama.tar.gz"])
    try:
        install_llama_cpp._asset(args)
    except SystemExit as exc:
        assert "sha256" in str(exc).lower()
    else:
        raise AssertionError("unverified custom assets must be rejected")


def test_llama_installer_dry_run_is_non_mutating(tmp_path, capsys):
    assert install_llama_cpp.main(["--output-dir", str(tmp_path), "--dry-run"]) == 0
    assert not list(tmp_path.iterdir())
    assert "sha256=" in capsys.readouterr().out


def test_llama_installer_rejects_external_archive_links(tmp_path):
    archive = tmp_path / "malicious.tar.gz"
    with tarfile.open(archive, "w:gz") as handle:
        info = tarfile.TarInfo("bundle/llama-cli")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        handle.addfile(info)

    with pytest.raises(RuntimeError, match="Unsafe archive link"):
        install_llama_cpp._safe_extract(archive, tmp_path / "out")


def test_llama_installer_accepts_internal_relative_symlink_chain(tmp_path):
    archive = tmp_path / "valid.tar.gz"
    with tarfile.open(archive, "w:gz") as handle:
        payload = b"library"
        info = tarfile.TarInfo("bundle/libdemo.so.1.0.0")
        info.size = len(payload)
        handle.addfile(info, io.BytesIO(payload))
        link = tarfile.TarInfo("bundle/libdemo.so.1")
        link.type = tarfile.SYMTYPE
        link.linkname = "libdemo.so.1.0.0"
        handle.addfile(link)
        link = tarfile.TarInfo("bundle/libdemo.so")
        link.type = tarfile.SYMTYPE
        link.linkname = "libdemo.so.1"
        handle.addfile(link)

    output = tmp_path / "out"
    install_llama_cpp._safe_extract(archive, output)
    assert (output / "bundle/libdemo.so").is_symlink()
    assert (output / "bundle/libdemo.so").resolve().read_text() == "library"


def test_force_update_keeps_existing_bundle_when_staged_version_fails(tmp_path):
    archive = tmp_path / "broken-update.tar.gz"
    _bundle_archive(archive, cli_body=b"#!/bin/sh\nexit 1\n")
    output = tmp_path / "bin"
    output.mkdir()
    old_bundle = output / "llama-cpp-b12400-cpu"
    old_bundle.mkdir()
    (old_bundle / "sentinel").write_text("old", encoding="utf-8")
    old_cli = old_bundle / "llama-cli"
    old_cli.write_text("#!/bin/sh\necho old\n", encoding="utf-8")
    old_cli.chmod(0o755)
    old_server = old_bundle / "llama-server"
    old_server.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    old_server.chmod(0o755)
    (output / "llama-cli").symlink_to(old_cli)
    (output / "llama-server").symlink_to(old_server)

    with pytest.raises(RuntimeError, match="failed --version"):
        install_llama_cpp._install_bundle(
            archive,
            output_dir=output,
            release="b12400",
            variant="cpu",
            force=True,
        )

    assert (old_bundle / "sentinel").read_text(encoding="utf-8") == "old"
    assert (output / "llama-cli").resolve() == old_cli
    assert (output / "llama-server").resolve() == old_server


def test_valid_bundle_update_swaps_bundle_and_launchers(tmp_path):
    archive = tmp_path / "valid-update.tar.gz"
    _bundle_archive(archive)
    output = tmp_path / "bin"
    output.mkdir()

    result = install_llama_cpp._install_bundle(
        archive,
        output_dir=output,
        release="b12400",
        variant="cpu",
        force=False,
    )

    assert result == output / "llama-cpp-b12400-cpu"
    assert (output / "llama-cli").is_symlink()
    assert os.access(output / "llama-cli", os.X_OK)
    assert (output / "llama-cli").resolve() == result / "llama-cli"
