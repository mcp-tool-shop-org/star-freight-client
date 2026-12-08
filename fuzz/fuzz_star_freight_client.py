"""Atheris fuzzing harness for star-freight-client pack importer and manifest validators.

Exercises CPU-only, network-free entrypoints:
- Subject slug validation and path-containment resolution
- Comma-separated --subjects argument parsing
- Export manifest JSON decoding and schema v1.0.0 validation
- Pack file relative-path safety and SHA-256 verification
- CLI argument handling against isolated temporary directories
"""

from __future__ import annotations

import contextlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

try:
    import atheris
except ImportError:  # pragma: no cover - native atheris wheel runs on Linux fuzzers
    atheris = None  # type: ignore[assignment]

if atheris is not None:  # pragma: no cover
    with atheris.instrument_imports():
        from import_packs import (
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
        from import_packs import main as cli_main
else:
    from import_packs import (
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
    from import_packs import main as cli_main

_MAX_INPUT_BYTES = 65_536


def _exercise_in_memory(text: str) -> None:
    for candidate in (text, text.splitlines()[0] if text else ""):
        with contextlib.suppress(PackImportError):
            slug = validate_subject_slug(candidate)
            resolve_contained_dir(ROOT / "assets" / "characters", slug)

        with contextlib.suppress(PackImportError):
            parse_subjects_arg(candidate)

    try:
        parsed: Any = json.loads(text)
    except ValueError:
        return

    with contextlib.suppress(PackImportError):
        validate_manifest_data(parsed)


def _exercise_disk_parsers(data: bytes, text: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        source_root = base / "source"
        target_root = base / "target"
        source_root.mkdir()
        target_root.mkdir()

        manifest_path = base / "manifest.json"
        manifest_path.write_bytes(data)
        try:
            manifest = load_and_validate_manifest(manifest_path)
        except PackImportError:
            manifest = None

        if manifest is not None:
            with contextlib.suppress(PackImportError):
                verify_pack_files(base, manifest)

        slug_candidate = text.splitlines()[0][:80] if text else ""
        with contextlib.suppress(PackImportError):
            slug = validate_subject_slug(slug_candidate)
            run_dir = source_root / slug / "run_001"
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "manifest.json").write_bytes(data)
            find_latest_run(source_root / slug)
            import_pack(slug, source_root, target_root)

        with contextlib.suppress(SystemExit):
            cli_main(
                [
                    "--source",
                    str(source_root),
                    "--target",
                    str(target_root),
                    "--subjects",
                    slug_candidate,
                ]
            )


def TestOneInput(data: bytes) -> None:  # noqa: N802 - Atheris entrypoint convention
    if not data or len(data) > _MAX_INPUT_BYTES:
        return

    text = data.decode("utf-8", errors="replace")
    _exercise_in_memory(text)
    _exercise_disk_parsers(data, text)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover
    if atheris is None:
        raise RuntimeError("atheris is required to run the continuous fuzzer (Linux/libFuzzer).")
    atheris.Setup(sys.argv if argv is None else argv, TestOneInput)
    atheris.Fuzz()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
