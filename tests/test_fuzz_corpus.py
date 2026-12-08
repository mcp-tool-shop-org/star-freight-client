"""Deterministic cross-platform corpus test for fuzz/fuzz_star_freight_client.py."""

from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fuzz.fuzz_star_freight_client import TestOneInput  # noqa: E402

_ADVERSARIAL_SEEDS: tuple[bytes, ...] = (
    b"{}",
    b"[]",
    b"null",
    b"123",
    b"..",
    b"../etc/passwd",
    b"..\\windows\\system32",
    b"sera_vale,\x00../evil",
    b'{"schema_version":"1.0.0","identity":{"subject_slug":"../bad"},"files":{}}',
    b'{"schema_version":"1.0.0","identity":{"subject_slug":"ok"},"files":{"../x.png":"'
    + b"a" * 64
    + b'"}}',
    b'{"schema_version":"1.0.0","identity":{"subject_slug":"ok"},"files":{"C:x.png":"'
    + b"a" * 64
    + b'"}}',
    b"\xff\xfe\x00\x01invalid-utf8",
)


def test_fuzz_corpus_handles_vendored_manifests_and_mutations() -> None:
    for manifest_path in sorted((ROOT / "assets" / "characters").glob("*/manifest.json")):
        TestOneInput(manifest_path.read_bytes())

    for seed in _ADVERSARIAL_SEEDS:
        TestOneInput(seed)

    rng = random.Random(20261208)
    for _ in range(250):
        size = rng.randint(1, 512)
        payload = bytes(rng.getrandbits(8) for _ in range(size))
        TestOneInput(payload)
