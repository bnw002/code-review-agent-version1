"""defensive_tenant_guc_rls_policies

Revision ID: 603c5d294a45
Revises: 3f9c1d2e4a6b
Create Date: 2026-08-04 20:15:00.000000

Critical bug found by actually querying `review` through the real,
non-superuser `cra_app` connection (Epic P5 development, while wiring
the feedback endpoint's RBAC check): every RLS policy since the initial
migration used the strict, 1-argument `current_setting('app.current_
repository_id')`, which raises a hard
`unrecognized configuration parameter` error for any session that has
never called `set_config` for that key yet — as opposed to gracefully
returning no rows. Confirmed directly: `SELECT * FROM review LIMIT 1`
via `cra_app` with no prior `set_config` call crashes outright. Every
FORCE-RLS'd table's policy has this same defect.

This alone does not make every affected call site correct (a query that
returns zero rows because the tenant scope was never set is still wrong
if the caller actually needed that row) — see the accompanying
application-layer fixes (threading `repository_id` through the arq job,
`SqlAlchemyReviewRepository`'s tenant-aware methods) for the rest of the
fix. This migration specifically prevents an ergonomically bad crash
from becoming the failure mode for a bug that should degrade to "sees
nothing", matching the recovery strategy every other RLS'd table already
assumes.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "603c5d294a45"
down_revision: str | None = "3f9c1d2e4a6b"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

_DIRECT_RLS_TABLES = (
    "review",
    "repository_config",
    "memory_chunk",
    "user_repository_role",
    "feature_flag_override",
    "rule_acceptance_stat",
)
_REVIEW_SUBQUERY_RLS_TABLES = ("review_task", "finding", "llm_call_log")

_STRICT_EXPR = "current_setting('app.current_repository_id')"
_LENIENT_EXPR = "NULLIF(current_setting('app.current_repository_id', true), '')"


def _replace_policy(table: str, old_using: str, new_using: str) -> None:
    op.execute(f"DROP POLICY {table}_tenant_isolation ON {table}")
    op.execute(f"CREATE POLICY {table}_tenant_isolation ON {table} USING ({new_using})")


def _review_subquery_clause(repository_id_expr: str) -> str:
    return (
        "review_id IN (SELECT id FROM review WHERE repository_id = "
        f"{repository_id_expr}::uuid)"
    )


def _feedback_clause(repository_id_expr: str) -> str:
    return (
        "finding_id IN (SELECT f.id FROM finding f JOIN review r "
        f"ON f.review_id = r.id WHERE r.repository_id = {repository_id_expr}::uuid)"
    )


def upgrade() -> None:
    for table in _DIRECT_RLS_TABLES:
        _replace_policy(
            table,
            f"repository_id = {_STRICT_EXPR}::uuid",
            f"repository_id = {_LENIENT_EXPR}::uuid",
        )
    for table in _REVIEW_SUBQUERY_RLS_TABLES:
        _replace_policy(
            table,
            _review_subquery_clause(_STRICT_EXPR),
            _review_subquery_clause(_LENIENT_EXPR),
        )
    _replace_policy(
        "feedback", _feedback_clause(_STRICT_EXPR), _feedback_clause(_LENIENT_EXPR)
    )


def downgrade() -> None:
    for table in _DIRECT_RLS_TABLES:
        _replace_policy(
            table,
            f"repository_id = {_LENIENT_EXPR}::uuid",
            f"repository_id = {_STRICT_EXPR}::uuid",
        )
    for table in _REVIEW_SUBQUERY_RLS_TABLES:
        _replace_policy(
            table,
            _review_subquery_clause(_LENIENT_EXPR),
            _review_subquery_clause(_STRICT_EXPR),
        )
    _replace_policy(
        "feedback", _feedback_clause(_LENIENT_EXPR), _feedback_clause(_STRICT_EXPR)
    )
