#!/usr/bin/env python3
"""Import sprite packs from the foundry exports into the client repo.

Usage:
    python scripts/import_packs.py [--source E:/AI/star-freight-foundry/exports]
    python scripts/import_packs.py --subjects sera_vale,drift_maw,scav_raider

Copies packs unchanged into assets/characters/{slug}/ with manifest intact.
Only copies the latest run for each subject.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path, PurePosixPath
from typing import Any

DEFAULT_SOURCE = Path("E:/AI/star-freight-foundry/exports")
TARGET = Path(__file__).parent.parent / "assets" / "characters"
EXPECTED_SCHEMA_VERSION = "1.0.0"

_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class PackImportError(ValueError):
    """Raised when a subject slug, manifest, or pack layout is invalid."""


def validate_subject_slug(slug: str) -> str:
    """Validate and normalize a character pack slug to prevent path traversal."""
    if not isinstance(slug, str):
        raise PackImportError("Subject slug must be a string")
    cleaned = slug.strip()
    if not cleaned or not _SLUG_RE.fullmatch(cleaned):
        raise PackImportError(f"Invalid subject slug: {slug!r}")
    return cleaned


def parse_subjects_arg(raw: str) -> list[str]:
    """Parse a comma-separated --subjects argument into validated unique slugs."""
    if not isinstance(raw, str):
        raise PackImportError("Subjects argument must be a string")
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    if not parts:
        raise PackImportError("No valid subject slugs provided in --subjects")
    seen: set[str] = set()
    result: list[str] = []
    for part in parts:
        slug = validate_subject_slug(part)
        if slug not in seen:
            seen.add(slug)
            result.append(slug)
    return result


def resolve_contained_dir(root: Path, slug: str) -> Path:
    """Resolve `root / slug` and verify it stays strictly within `root`."""
    valid_slug = validate_subject_slug(slug)
    root_resolved = root.resolve()
    candidate = (root_resolved / valid_slug).resolve()
    if candidate == root_resolved or not candidate.is_relative_to(root_resolved):
        raise PackImportError(f"Subject directory escapes root: {valid_slug!r}")
    return candidate


def _validate_manifest_relpath(relpath: str) -> PurePosixPath:
    """Validate a manifest file path entry as a safe relative POSIX path."""
    if not isinstance(relpath, str) or not relpath:
        raise PackImportError(f"Invalid manifest file path: {relpath!r}")
    if "\x00" in relpath or "\\" in relpath or relpath.startswith("/"):
        raise PackImportError(f"Unsafe manifest file path: {relpath!r}")
    if len(relpath) >= 2 and relpath[1] == ":":
        raise PackImportError(f"Drive-prefixed manifest file path: {relpath!r}")
    posix = PurePosixPath(relpath)
    if posix.is_absolute() or any(part in ("", ".", "..") for part in posix.parts):
        raise PackImportError(f"Path traversal in manifest file path: {relpath!r}")
    return posix


def validate_manifest_data(data: Any) -> dict[str, Any]:
    """Validate a parsed manifest dictionary against the v1.0.0 export contract."""
    if not isinstance(data, dict):
        raise PackImportError("Manifest root must be a JSON object")

    schema_version = data.get("schema_version")
    if schema_version != EXPECTED_SCHEMA_VERSION:
        raise PackImportError(
            f"Unsupported schema_version: {schema_version!r} "
            f"(expected {EXPECTED_SCHEMA_VERSION!r})"
        )

    identity = data.get("identity")
    if not isinstance(identity, dict):
        raise PackImportError("Manifest 'identity' must be an object")

    if "subject_slug" in identity:
        validate_subject_slug(identity["subject_slug"])

    if "display_name" in identity and not isinstance(identity["display_name"], str):
        raise PackImportError("Manifest 'identity.display_name' must be a string")

    files = data.get("files")
    if not isinstance(files, dict):
        raise PackImportError("Manifest 'files' must be an object")

    for relpath, digest in files.items():
        _validate_manifest_relpath(relpath)
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            raise PackImportError(f"Invalid SHA-256 digest for {relpath!r}: {digest!r}")

    return data


def load_and_validate_manifest(manifest_path: Path) -> dict[str, Any]:
    """Read, UTF-8 decode, parse, and validate a manifest.json file."""
    try:
        raw = manifest_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise PackImportError(f"Cannot read manifest {manifest_path}: {exc}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PackImportError(f"Invalid JSON in {manifest_path}: {exc}") from exc

    return validate_manifest_data(data)


def verify_pack_files(pack_dir: Path, manifest: dict[str, Any]) -> None:
    """Verify every file listed in `manifest['files']` exists with matching SHA-256."""
    pack_resolved = pack_dir.resolve()
    files: dict[str, str] = manifest["files"]
    for relpath, expected_digest in files.items():
        posix = _validate_manifest_relpath(relpath)
        candidate = (pack_resolved / Path(*posix.parts)).resolve()
        if not candidate.is_relative_to(pack_resolved) or not candidate.is_file():
            raise PackImportError(f"Missing pack file listed in manifest: {relpath}")
        actual_digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        if actual_digest != expected_digest:
            raise PackImportError(
                f"SHA-256 mismatch for {relpath}: expected {expected_digest}, got {actual_digest}"
            )


def find_latest_run(subject_dir: Path) -> Path | None:
    """Find the latest run directory for a subject (by mtime)."""
    if not subject_dir.is_dir():
        return None
    runs = [d for d in subject_dir.iterdir() if d.is_dir() and (d / "manifest.json").is_file()]
    if not runs:
        return None
    return max(runs, key=lambda d: d.stat().st_mtime)


def import_pack(
    subject_slug: str,
    source_root: Path,
    target_root: Path = TARGET,
    *,
    verify_hashes: bool = True,
) -> bool:
    """Import a single subject's latest pack after validating its manifest and files."""
    valid_slug = validate_subject_slug(subject_slug)
    subject_dir = resolve_contained_dir(source_root, valid_slug)
    if not subject_dir.is_dir():
        print(f"  SKIP {valid_slug}: not found in {source_root}")
        return False

    run_dir = find_latest_run(subject_dir)
    if run_dir is None:
        print(f"  SKIP {valid_slug}: no valid runs")
        return False

    manifest = load_and_validate_manifest(run_dir / "manifest.json")
    if verify_hashes:
        verify_pack_files(run_dir, manifest)

    target_dir = resolve_contained_dir(target_root, valid_slug)
    target_root.mkdir(parents=True, exist_ok=True)
    if target_dir.exists():
        shutil.rmtree(target_dir)

    shutil.copytree(run_dir, target_dir)

    name = manifest.get("identity", {}).get("display_name", valid_slug)
    file_count = len(manifest.get("files", {}))
    print(f"  OK   {name} ({valid_slug}) — {file_count} files")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import foundry sprite packs")
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help="Foundry exports directory",
    )
    parser.add_argument(
        "--subjects",
        type=str,
        default=None,
        help="Comma-separated subject slugs (default: all)",
    )
    parser.add_argument(
        "--target",
        type=Path,
        default=TARGET,
        help="Destination characters directory",
    )
    args = parser.parse_args(argv)

    if not args.source.is_dir():
        print(f"Source not found: {args.source}")
        return 1

    try:
        if args.subjects is not None:
            slugs = parse_subjects_arg(args.subjects)
        else:
            slugs = [
                validate_subject_slug(d.name)
                for d in sorted(args.source.iterdir())
                if d.is_dir()
            ]
    except PackImportError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    args.target.mkdir(parents=True, exist_ok=True)
    print(f"Importing {len(slugs)} packs from {args.source}")
    try:
        imported = sum(1 for s in slugs if import_pack(s, args.source, args.target))
    except PackImportError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"\nDone: {imported}/{len(slugs)} imported to {args.target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
