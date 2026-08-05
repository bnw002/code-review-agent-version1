#!/usr/bin/env bash
set -euo pipefail
# Rollback counterpart to scripts/deploy.sh (CRA-P8-02) — redeploys
# whatever tag was live immediately before the last deploy.sh call,
# recorded in .deploy-state/previous_tag. Invoked automatically by
# release.yml on smoke-test failure, or manually during the CRA-P8-06
# dry-run.

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
STATE_DIR="${STATE_DIR:-.deploy-state}"

if [ ! -f "$STATE_DIR/previous_tag" ]; then
  echo "rollback.sh: no previous_tag recorded in $STATE_DIR — nothing to roll back to" >&2
  exit 1
fi

RELEASE_TAG="$(cat "$STATE_DIR/previous_tag")"
export RELEASE_TAG

echo "Rolling back to $RELEASE_TAG: worker -> api -> frontend"
# --force-recreate: see the matching comment in scripts/deploy.sh — a
# rollback to a tag that happens to match what's already running (e.g.
# rolling back twice) must not silently no-op.
docker compose -f "$COMPOSE_FILE" up -d --force-recreate worker scheduler
docker compose -f "$COMPOSE_FILE" up -d --force-recreate api
docker compose -f "$COMPOSE_FILE" up -d --force-recreate frontend

echo "$RELEASE_TAG" > "$STATE_DIR/current_tag"