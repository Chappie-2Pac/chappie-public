from __future__ import annotations

import io
import tarfile

import pytest

from scripts import install_llama_cpp


def test_pinned_llama_asset_is_verified():
    args = install_llama_cpp.parse_args(["--variant", "cpu"])
    url, digest = install_llama_cpp._asset(args)

    assert "b12400" in url
    assert len(digest) == 64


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
