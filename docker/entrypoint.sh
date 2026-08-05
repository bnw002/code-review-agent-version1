#!/usr/bin/env sh
set -eu
# CRA-P8-05 (SPEC §19.5/§26.8): sources secrets from mounted files, not
# plaintext `.env.production` — the Compose-topology equivalent of
# Kubernetes' external-secrets operator (which syncs a real secrets
# manager into `Secret` objects an external-secrets-operator-adjacent
# controller mounts as files; Docker's native `secrets:` mechanism
# mounts files the exact same way, at /run/secrets/<name>).
#
# `app/config/settings.py`'s Pydantic Settings model reads plain
# CRA_*__* env vars (nested delimiter `__`) — unchanged by this script.
# Rather than retrofit pydantic-settings' `secrets_dir` onto the nested
# `env_nested_delimiter` model (a larger, riskier change), this
# entrypoint bridges the two: read each mounted secret file, export it
# under the env var name the existing Settings model already expects,
# then exec the real command. Any `CRA_*` var already set directly in
# the environment (e.g. non-secret config from `env_file:`) is left
# alone — only the specific secret-backed vars below are touched, and
# only if their file actually exists (so this script is a no-op, not a
# hard failure, when a given secret isn't mounted — e.g. local dev,
# which uses `.env` directly with no /run/secrets at all).

_maybe_export_from_file() {
  env_var_name="$1"
  secret_file="$2"
  if [ -f "$secret_file" ]; then
    export "$env_var_name"="$(cat "$secret_file")"
  fi
}

_maybe_export_from_file CRA_LLM__API_KEY /run/secrets/cra_llm_api_key
_maybe_export_from_file CRA_GITHUB__PRIVATE_KEY /run/secrets/cra_github_private_key
_maybe_export_from_file CRA_GITHUB__WEBHOOK_SECRET /run/secrets/cra_github_webhook_secret
_maybe_export_from_file CRA_SECURITY__JWT_SECRET /run/secrets/cra_security_jwt_secret
_maybe_export_from_file CRA_DATABASE__DSN /run/secrets/cra_database_dsn
_maybe_export_from_file CRA_DATABASE__APP_DSN /run/secrets/cra_database_app_dsn
_maybe_export_from_file CRA_REDIS__DSN /run/secrets/cra_redis_dsn

exec "$@"