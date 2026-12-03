#!/usr/bin/env python3
"""Build a complete, source-only public Chappie release staging tree.

The source is read from a Git tree, never from the whole working directory.
That keeps ignored runtime data, models, caches, credentials, and local state
out of a release even when they exist beside the checkout.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath
from typing import Dict, Iterable, List, Tuple


ROOT = Path(__file__).resolve().parents[1]

EXCLUDED_PATHS = {
    "Anmerkungen_des_Benutzers-erst-READ_ME.md-lesen.md",
    "CODEX_NOTES.md",
    "CONTEXT_CAPSULE.md",
    "HANDOFF_CODEX.md",
    "LEARN_BOOK.md",
    "LEARN_NOTICES.md",
    "MISTRAL_COPILOT_DRAFT.md",
    "STATUS_AUDIT.md",
    "plans/feature_training_material_intake.md",
    "help/LEARN_BOOK.md",
    "help/MISTRAL_COPILOT_DRAFT.md",
    "plans/PUBLIC_RELEASE_1.0_PLAN.md",
    # These are generated for each export and must never be hashed as source
    # files if an older staging manifest was accidentally committed.
    "PUBLIC_RELEASE_MANIFEST.json",
    "PUBLIC_RELEASE_MANIFEST.md",
}

# These files are retained in the private checkout only as historical
# experiments.  They talk to an external Ollama service and are deliberately
# not part of the supported or shipped Chappie 1.0 product path.
LEGACY_OLLAMA_PATHS = {
    "custom-llm-lab/data_curator/backup_classify_llm.py",
    "custom-llm-lab/data_curator/llm_instruction_builder.py",
    "custom-llm-lab/data_curator/teaching_unit_critic.py",
    "custom-llm-lab/data_curator/teaching_unit_critic_llm_local.py",
    "custom-llm-lab/data_curator/teaching_unit_extractor.py",
    "custom-llm-lab/data_curator/validate_llm.py",
    "custom-llm-lab/data_curator/tests/test_teaching_unit_extractor.py",
}

TEXT_SUFFIXES = {
    ".py",
    ".json",
    ".md",
    ".rst",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}
FINAL_RELEASE_VERSION = "1.0.0"
HANDOFF_VALIDATION_SCHEMA = "teaching-unit-review-handoff-validation-v1"
PROMOTION_SCHEMA = "teaching-unit-promotion-v1"
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a complete source-only public Chappie release tree."
    )
    parser.add_argument(
        "--output",
        required=False,
        type=Path,
        help="New output directory; required unless --dry-run is used.",
    )
    parser.add_argument(
        "--source-ref",
        default="HEAD",
        help="Git tree to export (default: HEAD).",
    )
    parser.add_argument(
        "--version",
        default="1.0.0",
        help="Release version to write into release metadata (default: 1.0.0).",
    )
    parser.add_argument(
        "--handoff-validation",
        type=Path,
        help="Passing hash-bound handoff validation required for the final 1.0.0 export.",
    )
    parser.add_argument(
        "--promotion-report",
        type=Path,
        help="Passing reviewed-unit promotion report required for the final 1.0.0 export.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report the export without creating the output directory.",
    )
    args = parser.parse_args()
    if not args.dry_run and args.output is None:
        parser.error("--output is required unless --dry-run is used")
    return args


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


def _resolve_commit(source_ref: str) -> str:
    """Resolve any Git revision (including ``^{tree}``) to its commit SHA."""

    try:
        return _git("rev-parse", f"{source_ref}^{{commit}}")
    except subprocess.CalledProcessError:
        tree_suffix = "^{tree}"
        if not source_ref.endswith(tree_suffix):
            raise
        base_ref = source_ref[: -len(tree_suffix)]
        if not base_ref:
            raise RuntimeError(
                f"A bare tree reference cannot identify a unique source commit: {source_ref}"
            )
        return _git("rev-parse", f"{base_ref}^{{commit}}")


def _archive_members(source_ref: str) -> Iterable[Tuple[str, bytes, int]]:
    archive = subprocess.run(
        ["git", "archive", "--format=tar", source_ref],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    with tarfile.open(fileobj=io.BytesIO(archive.stdout), mode="r:") as tar:
        for member in tar.getmembers():
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts:
                raise RuntimeError(f"unsafe archive path: {member.name}")
            if member.isdir():
                continue
            if not member.isfile():
                raise RuntimeError(f"unsupported non-file entry: {member.name}")
            fileobj = tar.extractfile(member)
            if fileobj is None:
                raise RuntimeError(f"could not read archive entry: {member.name}")
            yield member.name, fileobj.read(), member.mode


def _is_excluded(path: str) -> bool:
    name = PurePosixPath(path).name
    return (
        name == "AGENTS.md"
        or name.endswith(".AGENTS.md")
        or path in EXCLUDED_PATHS
        or path in LEGACY_OLLAMA_PATHS
    )


def _rewrite_text(path: str, text: str, version: str) -> str:
    suffix = PurePosixPath(path).suffix.lower()

    if suffix in {".md", ".rst", ".txt", ".yaml", ".yml"}:
        text = text.replace("/home/christoph", "/home/<user>")
        text = text.replace("/home/tuxedo", "/home/<user>")
        text = text.replace("LEARN_BOOK.md", "PROJECT_GLOSSARY.md")
        text = text.replace("LEARN_BOOK", "PROJECT_GLOSSARY")

    if path == "scripts/pipeline_speed_benchmark.py":
        text = text.replace(
            'DEFAULT_SOURCE = Path("/home/<user>/Downloads/test_daten_mix")',
            'DEFAULT_SOURCE = Path.home() / "Downloads" / "test_daten_mix"',
        )
        text = text.replace(
            'DEFAULT_SOURCE = Path("/home/christoph/Downloads/test_daten_mix")',
            'DEFAULT_SOURCE = Path.home() / "Downloads" / "test_daten_mix"',
        )

    if path == "pyproject.toml":
        text = re.sub(
            r'(?m)^version\s*=\s*"[^"]+"$',
            f'version = "{version}"',
            text,
            count=1,
        )

    if path == "README.md":
        text = text.replace("Chappie_1.0-alpha", f"Chappie_{version.rsplit('.', 1)[0]}")
        text = re.sub(
            r"(?m)^Release baseline:\s*[^\n]+$",
            f"Release baseline: {version}.",
            text,
        )

    if path == "chappie_core/config.py":
        text = re.sub(
            r'(?m)^(\s*system_version:\s*str\s*=\s*)"[^"]+"$',
            rf'\g<1>"{version}"',
            text,
        )

    if path == "chappie_core/self_description.py":
        text = re.sub(
            r'(?m)^(\s*"version":\s*)"[^"]+"([,\s]*)$',
            rf'\g<1>"{version}"\g<2>',
            text,
        )

    if path == "CHAPPIE_PROJEKT_DOKUMENTATION.md":
        text = re.sub(
            r"(?m)^Status:\s*`[^`]+`$",
            f"Status: `{version}`",
            text,
        )

    return text


def _rewrite(path: str, payload: bytes, version: str) -> bytes:
    suffix = PurePosixPath(path).suffix.lower()
    if suffix not in TEXT_SUFFIXES and path != "scripts/pipeline_speed_benchmark.py":
        return payload
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError:
        return payload
    return _rewrite_text(path, text, version).encode("utf-8")


def _write_file(output: Path, path: str, payload: bytes, source_mode: int = 0o644) -> str:
    target = output / Path(*PurePosixPath(path).parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    mode = 0o755 if source_mode & 0o111 else 0o644
    target.chmod(mode)
    return hashlib.sha256(payload).hexdigest()


def _write_manifests(
    output: Path,
    *,
    source_ref: str,
    source_commit: str,
    version: str,
    included: Dict[str, str],
    excluded: List[str],
) -> None:
    payload = {
        "release_version": version,
        "source_ref": source_ref,
        "source_commit": source_commit,
        "source_only": True,
        "included_file_count": len(included),
        "excluded_file_count": len(excluded),
        "excluded_files": excluded,
        "legacy_unsupported_files": sorted(set(excluded) & LEGACY_OLLAMA_PATHS),
        "sha256": dict(sorted(included.items())),
    }
    (output / "PUBLIC_RELEASE_MANIFEST.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output / "PUBLIC_RELEASE_MANIFEST.json").chmod(0o644)
    lines = [
        "# Chappie Public Release Manifest",
        "",
        f"- Release version: `{version}`",
        f"- Source commit: `{source_commit}`",
        f"- Included source files: `{len(included)}`",
        f"- Excluded private/internal files: `{len(excluded)}`",
        f"- Excluded legacy Ollama archive files: `{len(set(excluded) & LEGACY_OLLAMA_PATHS)}`",
        "- Runtime data, models, caches, credentials, and local state are not read from the working tree.",
        "",
        "The JSON manifest contains the complete SHA-256 inventory of the included source files; the generated manifests are not part of that inventory.",
        "",
    ]
    (output / "PUBLIC_RELEASE_MANIFEST.md").write_text("\n".join(lines), encoding="utf-8")
    (output / "PUBLIC_RELEASE_MANIFEST.md").chmod(0o644)


def _load_json_object(path: Path, label: str) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not read {label}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{label} must contain a JSON object")
    return payload


def _require_final_release_gate(
    *,
    handoff_validation: Path | None,
    promotion_report: Path | None,
) -> None:
    if handoff_validation is None or promotion_report is None:
        raise ValueError(
            "final 1.0.0 export requires --handoff-validation and --promotion-report "
            "from the completed human review gate"
        )
    handoff = _load_json_object(handoff_validation, "handoff validation")
    promotion = _load_json_object(promotion_report, "promotion report")
    if handoff.get("schema") != HANDOFF_VALIDATION_SCHEMA:
        raise ValueError("handoff validation has an unsupported schema")
    if handoff.get("status") != "ok" or handoff.get("human_gate") != "pass":
        raise ValueError("handoff validation does not prove a passing human gate")
    if handoff.get("promotion") != "blocked":
        raise ValueError("handoff validation has an unexpected promotion state")
    if handoff.get("errors") not in ([], None):
        raise ValueError("handoff validation contains errors")
    review_outputs = handoff.get("review_outputs")
    if not isinstance(review_outputs, dict):
        raise ValueError("handoff validation has no review output status")
    for label in ("reviewer_a", "reviewer_b", "agreement", "control_gold"):
        if review_outputs.get(label) != "present":
            raise ValueError(f"handoff validation is missing required output: {label}")
    if promotion.get("schema") != PROMOTION_SCHEMA:
        raise ValueError("promotion report has an unsupported schema")
    if promotion.get("status") != "pass" or promotion.get("promotion") != "eligible_for_training":
        raise ValueError("promotion report is not a successful reviewed-unit promotion")
    if promotion.get("errors") not in ([], None):
        raise ValueError("promotion report contains errors")
    counts = promotion.get("counts")
    if not isinstance(counts, dict):
        raise ValueError("promotion report has no counts")
    for field, minimum in (("packet", 220), ("records", 220)):
        try:
            value = int(counts.get(field, -1))
        except (TypeError, ValueError):
            value = -1
        if value < minimum:
            raise ValueError(f"promotion report does not meet the {field} release floor")
    control_gold_hash = str(promotion.get("control_gold_sha256") or "").strip()
    if not SHA256_RE.fullmatch(control_gold_hash):
        raise ValueError("promotion report has no bound control-gold hash")
    artifact_hashes = handoff.get("artifact_hashes")
    if not isinstance(artifact_hashes, dict):
        raise ValueError("handoff validation has no artifact hashes")
    for field in ("packet", "records"):
        handoff_hash = str(artifact_hashes.get(field) or "").strip()
        promotion_hash = str(promotion.get(f"{field}_sha256") or "").strip()
        if not SHA256_RE.fullmatch(handoff_hash) or promotion_hash != handoff_hash:
            raise ValueError(f"promotion report is not bound to the handoff {field}")
    agreement = promotion.get("agreement")
    if not isinstance(agreement, dict) or agreement.get("status") != "pass":
        raise ValueError("promotion report has no passing agreement")


def build_release(
    output: Path,
    source_ref: str,
    version: str,
    *,
    handoff_validation: Path | None = None,
    promotion_report: Path | None = None,
) -> Dict[str, object]:
    if output.exists():
        raise FileExistsError(f"output already exists: {output}")
    if version == FINAL_RELEASE_VERSION:
        _require_final_release_gate(
            handoff_validation=handoff_validation,
            promotion_report=promotion_report,
        )
    source_commit = _resolve_commit(source_ref)
    included: Dict[str, str] = {}
    excluded: List[str] = []
    output.mkdir(parents=True)
    for path, payload, mode in _archive_members(source_commit):
        if _is_excluded(path):
            excluded.append(path)
            continue
        included[path] = _write_file(
            output,
            path,
            _rewrite(path, payload, version),
            source_mode=mode,
        )
    _write_manifests(
        output,
        source_ref=source_ref,
        source_commit=source_commit,
        version=version,
        included=included,
        excluded=sorted(excluded),
    )
    return {
        "source_commit": source_commit,
        "included_file_count": len(included),
        "excluded_file_count": len(excluded),
        "excluded_files": sorted(excluded),
    }


def main() -> int:
    args = _parse_args()
    try:
        if args.version == FINAL_RELEASE_VERSION:
            _require_final_release_gate(
                handoff_validation=args.handoff_validation,
                promotion_report=args.promotion_report,
            )
        if args.dry_run:
            source_commit = _resolve_commit(args.source_ref)
            paths = [path for path, _payload, _mode in _archive_members(source_commit)]
            excluded = sorted(path for path in paths if _is_excluded(path))
            included = [path for path in paths if path not in excluded]
            print(json.dumps({
                "source_commit": source_commit,
                "included_file_count": len(included),
                "excluded_file_count": len(excluded),
                "excluded_files": excluded,
            }, indent=2))
            return 0
        result = build_release(
            args.output,
            args.source_ref,
            args.version,
            handoff_validation=args.handoff_validation,
            promotion_report=args.promotion_report,
        )
    except (FileExistsError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Release staging blocked: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"output": str(args.output), **result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
