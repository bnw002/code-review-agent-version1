"""fix_feature_flag_override_null_rls

Revision ID: f938d4558e22
Revises: 603c5d294a45
Create Date: 2026-08-05 10:00:00.000000

Real bug found while building Epic P6's global settings screen (UI-10):
`feature_flag_override.repository_id` is nullable — a NULL row represents
a platform-wide, non-tenant-scoped setting (SPEC's own design; the same
category `user`/`repository`/`audit_log` already fall into) — but its
RLS policy was the same plain `repository_id = current_setting(...)::uuid`
equality check every other direct-column table uses. In SQL, `NULL =
anything` is never TRUE, so a global row could never satisfy this policy
under ANY tenant scope, including no scope at all. Confirmed directly:
inserting a row with `repository_id = NULL` and querying it back via
`cra_app` with a tenant GUC set returned zero rows. Fixed by admitting
NULL rows unconditionally (they aren't tenant data to isolate) while
keeping the existing per-repository isolation for non-NULL rows.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f938d4558e22"
down_revision: str | None = "603c5d294a45"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

_OLD_USING = (
    "repository_id = NULLIF(current_setting('app.current_repository_id', true), "
    "'')::uuid"
)
_NEW_USING = (
    "repository_id IS NULL OR repository_id = "
    "NULLIF(current_setting('app.current_repository_id', true), '')::uuid"
)


def upgrade() -> None:
    op.execute(
        "DROP POLICY feature_flag_override_tenant_isolation ON feature_flag_override"
    )
    op.execute(
        "CREATE POLICY feature_flag_override_tenant_isolation ON "
        f"feature_flag_override USING ({_NEW_USING})"
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY feature_flag_override_tenant_isolation ON feature_flag_override"
    )
    op.execute(
        "CREATE POLICY feature_flag_override_tenant_isolation ON "
        f"feature_flag_override USING ({_OLD_USING})"
    )
