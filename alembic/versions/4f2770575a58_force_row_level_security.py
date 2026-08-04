"""force_row_level_security

Revision ID: 4f2770575a58
Revises: 1ee130edddfb
Create Date: 2026-08-04 18:36:54.388189

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4f2770575a58"
down_revision: str | None = "1ee130edddfb"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

# Critical fix: `ENABLE ROW LEVEL SECURITY` (the initial migration) does
# NOT apply RLS policies to a table's own owner — and the app's database
# user (`cra`) owns every one of these tables, since it ran the
# migrations that created them. Without `FORCE ROW LEVEL SECURITY`, every
# policy from the initial migration was structurally present but
# completely inert for the app's own connections — verified directly: a
# row inserted for one repository remained visible after setting
# app.current_repository_id to an unrelated UUID. SPEC §16.9 requires RLS
# as defense-in-depth specifically for the app's own query path, so an
# RLS setup the app's own connections bypass provides no defense at all.
_TENANT_SCOPED_TABLES = (
    "review",
    "repository_config",
    "memory_chunk",
    "user_repository_role",
    "feature_flag_override",
    "review_task",
    "finding",
    "llm_call_log",
    "feedback",
)


def upgrade() -> None:
    for table in _TENANT_SCOPED_TABLES:
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in _TENANT_SCOPED_TABLES:
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
