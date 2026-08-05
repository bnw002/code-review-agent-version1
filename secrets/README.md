# Secrets (CRA-P8-05)

This directory holds the *files* `docker-compose.prod.yml`'s top-level
`secrets:` block mounts into the `api`/`worker`/`scheduler` containers
at `/run/secrets/<name>` — `docker/entrypoint.sh` reads each one and
exports it as the corresponding `CRA_*` env var before starting the
real process. Everything except this README is git-ignored: these
files are populated by whatever syncs from the org's real secrets
manager (Vault / AWS Secrets Manager / equivalent, provisioned in
`P0-9`) immediately before `docker compose -f docker-compose.prod.yml
up`, never committed, never hand-typed into `.env.production`.

This is the Compose-topology equivalent of Kubernetes' external-secrets
operator — same principle (secrets live in a real secrets manager, are
synced to files/objects a container mounts, and are never plaintext in
version control), different mechanism (a file sync step + Docker
secrets vs. a `Secret` object + external-secrets-operator CRD).

| File | Env var it becomes | Used by |
|---|---|---|
| `cra_llm_api_key` | `CRA_LLM__API_KEY` | api, worker |
| `cra_github_private_key` | `CRA_GITHUB__PRIVATE_KEY` | api, worker |
| `cra_github_webhook_secret` | `CRA_GITHUB__WEBHOOK_SECRET` | api |
| `cra_security_jwt_secret` | `CRA_SECURITY__JWT_SECRET` | api |
| `cra_database_dsn` | `CRA_DATABASE__DSN` | api, worker, scheduler |
| `cra_database_app_dsn` | `CRA_DATABASE__APP_DSN` | api, worker, scheduler |
| `cra_redis_dsn` | `CRA_REDIS__DSN` | api, worker, scheduler |

Each file's content is the raw value with no trailing newline processing
needed — `entrypoint.sh` uses `$(cat ...)`, which already strips a
trailing newline the same way shell command substitution always does.

## Rotation

Docker secrets mounted this way are read once, by `entrypoint.sh`, at
container start — they are **not** hot-reloaded inside a running
container. Rotating a secret means: update the file this directory's
real (git-ignored) copy points at, then re-run `scripts/deploy.sh
<same-release-tag>` — which force-recreates every container (picking up
the new secret content on the next `entrypoint.sh` run), the same
rolling worker→api→frontend sequence used for a normal deploy.

`deploy.sh`/`rollback.sh` use `docker compose up -d --force-recreate`
specifically because of this: plain `docker compose up -d` skips
recreating a container whose compose *config* hasn't changed, which
would silently no-op a same-tag redeploy — confirmed directly by
rotating a secret file, redeploying without `--force-recreate` (the
running container kept its stale value, verified via `/proc/1/environ`),
then again with the flag (the new value took effect).

This is the Compose-topology's honest equivalent of "pod restarts on
secret rotation": it requires the explicit redeploy step already used
for every deploy, not an automatic file-watcher — Kubernetes' external-
secrets operator + a reloader controller is what makes that step
automatic, and this topology doesn't have an equivalent to that specific
piece without adopting Swarm or Kubernetes.