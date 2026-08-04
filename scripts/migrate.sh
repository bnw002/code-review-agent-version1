#!/usr/bin/env bash
set -euo pipefail
# Single entrypoint for running migrations — used identically by local dev,
# CI, and the release pipeline's migration step (SPEC §26.6, DEP-03).
uv run alembic upgrade head