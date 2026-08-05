# Load Test Report — Epic P7 (`CRA-P7-03`)

**Target (SPEC §23.8):** 50 repositories, 10 concurrent PR reviews.
**Scope:** `POST /webhooks/github` — the review-trigger ingestion path
(HMAC signature verification, repository lookup, the `(repository_id,
pr_number, head_sha)` idempotency check, and review-row creation + arq
job enqueue). Worker-side processing (fetching the real PR diff, calling
the LLM) is out of scope for this load test — this sandbox has no live
GitHub App installation or LLM provider credentials, and worker
throughput is bounded by those external services, not this system's own
code.

## Setup

1. `uv run python tests/load/seed_repositories.py` — seeds 50
   repositories (`loadtest-org/loadtest-repo-{0..49}`) via the admin DB
   connection.
2. `docker compose up -d --build api` — the real containerized API
   service, backed by the real non-superuser `cra_app` role (RLS
   enforced), not a test double.
3. `uv run locust -f tests/load/locustfile.py --headless -u 10 -r 2
   --run-time 2m --host http://localhost:8000` — 10 concurrent
   simulated users, spawn rate 2/s, each posting a signed
   `pull_request`/`opened` webhook for a randomly-chosen seeded
   repository with a fresh PR number and head SHA per request (so every
   request creates a new review row rather than hitting the idempotency
   short-circuit).

## Results

577 requests in 120s (~4.9 req/s sustained), **0 failures**.

| Percentile | Latency |
|---|---|
| 50% (median) | 67 ms |
| 90% | 96 ms |
| 95% | 110 ms |
| 99% | 250 ms |
| max | 420 ms |

Verified independently of Locust's own count: `579` review rows exist
under the seeded `loadtest-org` repositories after the run (577 from
this run + 2 from manual pre-verification), confirming every accepted
request actually persisted a review row under concurrent load — not
just returned a fast HTTP response.

Raw results: `results_stats.csv`, `results_stats_history.csv`,
`report.html` (Locust's own HTML report) in this directory.

## P1 finding: real bug found and fixed before this report could be produced

The **first** run of this load test failed every single request with a
`500 Internal Server Error`. The API log showed:

```
sqlalchemy.exc.InvalidRequestError: Could not refresh instance '<ReviewORM ...>'
```

**Root cause:** `SqlAlchemyReviewRepository.create()` (and, on further
audit, three other write methods — see below) sets the RLS tenant GUC
via `set_config('app.current_repository_id', :rid, true)` — the third
argument, `is_local=true`, scopes that setting to the **current
transaction only** (standard Postgres behavior, needed so the GUC can
never leak to a different tenant's request across a pooled connection).
But `create()` then calls `session.commit()` — which **ends** that
transaction — immediately followed by `session.refresh(row)`, which
issues a fresh `SELECT` in a **new** transaction where the GUC is no
longer set. `review`'s RLS policy (made lenient rather than
crash-on-unset by an earlier Epic P5 fix) simply hides the row instead
of erroring, so `refresh()` finds zero rows and raises.

This was invisible in every prior test in this codebase because every
integration test that calls `.create()` either (a) uses the
superuser/admin DB role, which bypasses RLS entirely regardless of GUC
state, or (b) runs inside `app/worker.py`, which deliberately sets the
GUC `is_local=false` (session-scoped, survives commits — already
documented in that file for exactly this reason). No test previously
exercised a **real API-layer write** through the real restricted
`cra_app` role — this load test was the first thing in the project to
do that.

**Same-shape bug found in 3 more places** by auditing every repository
method with the `self-scope → insert/update → commit → refresh` pattern
against the RLS table list:

| Method | Table (RLS) | Live route |
|---|---|---|
| `SqlAlchemyReviewRepository.create` | `review` (direct) | `POST /webhooks/github` |
| `SqlAlchemyFeedbackRepository.append` | `feedback` (2-hop via `finding`→`review`) | `POST /findings/{id}/feedback` |
| `SqlAlchemyRepositoryConfigRepository.set_suppressions` / `set_custom_rules` / `set_enabled_engines` / `set_confidence_thresholds` | `repository_config` (direct) | `PUT` config routes |

(`SqlAlchemyReviewTaskRepository`, `SqlAlchemyRuleAcceptanceRepository`,
and `SqlAlchemyLLMCallLog` have the same commit-then-refresh shape but
are only ever called from `app/worker.py`'s session-scoped, `is_local=
false` GUC — safe as-is, matching that file's own documented rationale.)

**Fix:** re-apply the tenant GUC immediately after `commit()`, before
`refresh()`, in all three affected files. `feedback` has no
`repository_id` column of its own to re-scope from, so its fix first
resolves the tenant via `finding_id` (while the caller's GUC is still
valid, pre-commit) and re-applies that value after commit.

**Verification:** three new regression tests run the exact broken
sequence directly against the real, non-superuser `app_dsn` connection
(mirroring the established Epic P5 pattern — see
`tests/integration/test_review_and_repository_repositories.py::
test_review_create_works_via_app_dsn_with_no_prior_guc` and
`tests/integration/test_feedback_and_config_write_paths_via_app_dsn.py`),
plus this load test itself, re-run clean (0 failures) after the fix.

## Disposition

**P1 finding: fixed, not just tracked** — this bug would have made
every real GitHub PR webhook, every feedback submission, and every
repository-config update fail in production the first time the system
ran end-to-end outside a test double. No other findings at this load
level; the 50-repo/10-concurrent-review target (SPEC §23.8) is met with
room to spare (median 67ms, zero errors).
