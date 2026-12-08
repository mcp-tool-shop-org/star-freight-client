"""Unit tests for scripts/import_packs.py and vendored character pack integrity."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from import_packs import (  # noqa: E402
    PackImportError,
    find_latest_run,
    import_pack,
    load_and_validate_manifest,
    parse_subjects_arg,
    resolve_contained_dir,
    validate_manifest_data,
    validate_subject_slug,
    verify_pack_files,
)
from import_packs import main as cli_main  # noqa: E402


def _write_valid_pack(run_dir: Path, slug: str = "test_unit", display_name: str = "Test") -> None:
    albedo_dir = run_dir / "albedo"
    albedo_dir.mkdir(parents=True, exist_ok=True)
    png_bytes = b"\x89PNG\r\n\x1a\nfakepng"
    sprite_path = albedo_dir / "front.png"
    sprite_path.write_bytes(png_bytes)
    digest = hashlib.sha256(png_bytes).hexdigest()
    manifest = {
        "schema_version": "1.0.0",
        "identity": {"subject_slug": slug, "display_name": display_name},
        "files": {"albedo/front.png": digest},
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_vendored_character_packs_validate_and_match_hashes() -> None:
    char_root = ROOT / "assets" / "characters"
    manifests = sorted(char_root.glob("*/manifest.json"))
    assert len(manifests) >= 3
    for manifest_path in manifests:
        manifest = load_and_validate_manifest(manifest_path)
        verify_pack_files(manifest_path.parent, manifest)


@pytest.mark.parametrize(
    "bad_slug",
    [
        "",
        "   ",
        ".",
        "..",
        "../outside",
        "..\\outside",
        "a/b",
        "a\\b",
        "bad\x00slug",
        "-leading-dash",
        "_leading_underscore",
        "has spaces",
        "x" * 65,
    ],
)
def test_validate_subject_slug_rejects_traversal_and_invalid(bad_slug: str) -> None:
    with pytest.raises(PackImportError):
        validate_subject_slug(bad_slug)


def test_resolve_contained_dir_keeps_path_inside_root(tmp_path: Path) -> None:
    resolved = resolve_contained_dir(tmp_path, "sera_vale")
    assert resolved == (tmp_path / "sera_vale").resolve()


def test_parse_subjects_arg_deduplicates_and_rejects_empty() -> None:
    assert parse_subjects_arg("sera_vale, drift_maw, sera_vale,") == ["sera_vale", "drift_maw"]
    with pytest.raises(PackImportError):
        parse_subjects_arg("")
    with pytest.raises(PackImportError):
        parse_subjects_arg(" , , ")
    with pytest.raises(PackImportError):
        parse_subjects_arg("sera_vale,../evil")


def test_validate_manifest_rejects_traversal_and_bad_digest() -> None:
    with pytest.raises(PackImportError):
        validate_manifest_data([])

    with pytest.raises(PackImportError):
        validate_manifest_data({"schema_version": "2.0.0", "identity": {}, "files": {}})

    with pytest.raises(PackImportError):
        validate_manifest_data(
            {
                "schema_version": "1.0.0",
                "identity": {"subject_slug": "ok"},
                "files": {"../escape.png": "a" * 64},
            }
        )

    with pytest.raises(PackImportError):
        validate_manifest_data(
            {
                "schema_version": "1.0.0",
                "identity": {"subject_slug": "ok"},
                "files": {"albedo/front.png": "not-a-sha256"},
            }
        )


def test_import_pack_selects_latest_run_and_preserves_existing_on_bad_manifest(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"

    older = source / "sera_vale" / "run_1"
    newer = source / "sera_vale" / "run_2"
    _write_valid_pack(older, "sera_vale", "Older Sera")
    _write_valid_pack(newer, "sera_vale", "Newer Sera")
    os.utime(older, (1_700_000_000, 1_700_000_000))
    os.utime(newer, (1_700_000_100, 1_700_000_100))

    assert find_latest_run(source / "sera_vale") == newer
    assert import_pack("sera_vale", source, target) is True
    imported_manifest = json.loads((target / "sera_vale" / "manifest.json").read_text("utf-8"))
    assert imported_manifest["identity"]["display_name"] == "Newer Sera"

    # Corrupt newest run manifest and verify existing target pack is preserved.
    corrupt = source / "sera_vale" / "run_3"
    corrupt.mkdir(parents=True)
    (corrupt / "manifest.json").write_text("{broken json", encoding="utf-8")
    os.utime(corrupt, (1_700_000_200, 1_700_000_200))

    with pytest.raises(PackImportError):
        import_pack("sera_vale", source, target)

    still_valid = json.loads((target / "sera_vale" / "manifest.json").read_text("utf-8"))
    assert still_valid["identity"]["display_name"] == "Newer Sera"


def test_cli_main_returns_error_on_missing_source_or_bad_subjects(tmp_path: Path) -> None:
    assert cli_main(["--source", str(tmp_path / "missing")]) == 1

    source = tmp_path / "source"
    source.mkdir()
    assert cli_main(["--source", str(source), "--subjects", "../escape"]) == 2
    assert cli_main(["--source", str(source), "--subjects", ""]) == 2
