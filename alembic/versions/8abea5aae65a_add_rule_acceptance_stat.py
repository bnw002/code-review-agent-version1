"""add_rule_acceptance_stat

Revision ID: 8abea5aae65a
Revises: 0f74bcc48afb
Create Date: 2026-08-04 20:00:00.000000

Schema correction found while building Epic P5's Learning Pipeline
(CRA-P5-04): SPEC §11.3 names `ConfidenceScorer`'s historical-acceptance
signal but the 12-table schema has no place to durably persist it. This
is the direct-column RLS tier (SPEC §16.9), same pattern as
`memory_chunk`.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8abea5aae65a"
down_revision: str | None = "0f74bcc48afb"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rule_acceptance_stat",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("uuid_generate_v7()"),
            nullable=False,
        ),
        sa.Column("repository_id", sa.UUID(), nullable=False),
        sa.Column("rule_id", sa.String(length=128), nullable=False),
        sa.Column("accepted_count", sa.Integer(), nullable=False),
        sa.Column("rejected_count", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["repository_id"], ["repository.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "repository_id", "rule_id", name="uq_rule_acceptance_stat_repo_rule"
        ),
    )
    op.create_index(
        op.f("ix_rule_acceptance_stat_repository_id"),
        "rule_acceptance_stat",
        ["repository_id"],
        unique=False,
    )

    # --- Row-Level Security (SPEC §16.9) — direct-column tier, same
    # policy shape as memory_chunk/repository_config in the initial
    # migration, FORCE'd immediately (not deferred to a later migration
    # the way the original direct-column tables' FORCE was, since Epic P3
    # already found and fixed that ordering bug once).
    op.execute("ALTER TABLE rule_acceptance_stat ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rule_acceptance_stat FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY rule_acceptance_stat_tenant_isolation ON rule_acceptance_stat "
        "USING (repository_id = current_setting('app.current_repository_id')::uuid)"
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS rule_acceptance_stat_tenant_isolation "
        "ON rule_acceptance_stat"
    )
    op.drop_index(
        op.f("ix_rule_acceptance_stat_repository_id"),
        table_name="rule_acceptance_stat",
    )
    op.drop_table("rule_acceptance_stat")
