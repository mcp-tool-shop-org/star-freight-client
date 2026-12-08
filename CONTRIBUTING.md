# Contributing to star-freight-client

Thank you for contributing to **star-freight-client** (`mcp-tool-shop-org/star-freight-client`).

## Development Setup

Python tooling (`scripts/import_packs.py`, tests, and fuzzing) targets Python 3.11+ and uses
[uv](https://docs.astral.sh/uv/) with a committed `uv.lock`:

```bash
git clone https://github.com/mcp-tool-shop-org/star-freight-client.git
cd star-freight-client
uv sync --frozen --dev
```

For the Astro/Starlight docs site under `site/` (Node.js 22+):

```bash
cd site
npm ci
npm run build
```

## Running Verification

Run Python lint, strict tests, and dependency audits without launching Godot GUI:

```bash
uv run ruff check scripts fuzz tests
uv run pytest -W error -q
uv run python -m pip_audit -s osv --skip-editable --progress-spinner off
```

Run site dependency audit and build:

```bash
cd site
npm audit --audit-level=high
npm run build
```

Run structure and manifest checks:

```bash
bash verify.sh
```

Whenever tracked files or directories change, update and verify the committed Atlas repository map:

```bash
npx --yes @dogfood-lab/atlas@1.28.0 map
npx --yes @dogfood-lab/atlas@1.28.0 check
```

## Fuzzing

An Atheris fuzz harness lives at `fuzz/fuzz_star_freight_client.py`, exercising subject slug
validation, path-containment resolution, manifest schema v1.0.0 validation, SHA-256 pack
verification, and CLI argument parsing.

A deterministic cross-platform seed and random-byte corpus runs under `pytest` on every OS:

```bash
uv run pytest -W error tests/test_fuzz_corpus.py -v
```

On Linux with `atheris` installed, run continuous coverage-guided fuzzing directly:

```bash
python fuzz/fuzz_star_freight_client.py -max_total_time=60
```

## Pull Request Workflow

1. Create a focused branch from `main`.
2. Add or update tests alongside any parser, importer, or validator change.
3. Keep all GitHub Actions workflow `uses:` steps pinned to 40-character commit SHAs with `# vX.Y.Z` comments and least-privilege `permissions:`.
4. Ensure `ruff check`, `pytest -W error`, `pip_audit`, `npm audit --audit-level=high`, `npm run build`, and `@dogfood-lab/atlas@1.28.0 check` pass.
5. Open a pull request against `main` describing what changed and why.

For security vulnerabilities, do **not** open a public issue; follow [SECURITY.md](SECURITY.md).
