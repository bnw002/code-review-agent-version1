#!/usr/bin/env bash
set -euo pipefail
# Single entrypoint for the Compose-staging topology's rolling deploy
# (CRA-P8-02, SPEC §26.6 ordering: migrate -> worker -> api -> frontend
# — migration itself is scripts/migrate.sh, run before this by the
# release pipeline, not by this script). Used identically by CI
# (release.yml) and by an engineer running it manually during the
# CRA-P8-06 rollback dry-run — same convention scripts/migrate.sh
# already established.
#
# Usage: scripts/deploy.sh <release_tag>

RELEASE_TAG="${1:?usage: deploy.sh <release_tag>}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
STATE_DIR="${STATE_DIR:-.deploy-state}"
mkdir -p "$STATE_DIR"

# Record whatever was live *before* this deploy as the rollback target —
# only overwritten here, never by rollback.sh itself, so a rollback
# followed by another rollback doesn't lose the one known-good tag.
if [ -f "$STATE_DIR/current_tag" ]; then
  cp "$STATE_DIR/current_tag" "$STATE_DIR/previous_tag"
fi
echo "$RELEASE_TAG" > "$STATE_DIR/current_tag"

export RELEASE_TAG

echo "Deploying $RELEASE_TAG: worker -> api -> frontend"
# --force-recreate: plain `docker compose up -d` skips recreating a
# container whose *compose config* hasn't changed — which silently
# no-ops a redeploy whenever RELEASE_TAG is unchanged (secrets/README.md's
# rotation path: rotate the mounted secret file, redeploy the *same*
# tag) or whenever this same tag is redeployed for any other reason.
# Confirmed by testing secret rotation directly: without this flag, a
# redeployed container kept its original entrypoint.sh-sourced env var
# even after the underlying secret file's content changed on disk.
docker compose -f "$COMPOSE_FILE" up -d --force-recreate worker scheduler
docker compose -f "$COMPOSE_FILE" up -d --force-recreate api
docker compose -f "$COMPOSE_FILE" up -d --force-recreate frontend