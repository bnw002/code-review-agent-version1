"""add_review_head_sha

Revision ID: 1ee130edddfb
Revises: 8657dbfb883d
Create Date: 2026-08-04 18:10:03.639337

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1ee130edddfb"
down_revision: str | None = "8657dbfb883d"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    # FR-CORE-01 requires review idempotency keyed on (repository_id,
    # pr_number, head_sha) — SPEC §16.3's own ER diagram omits this column
    # despite the business rule naming it; added here as a schema
    # correction. autogenerate also proposed dropping/recreating
    # ix_memory_chunk_embedding_hnsw (a false positive: that index was
    # created via raw op.execute in the initial migration, not ORM
    # metadata, so autogenerate doesn't know about it) — removed from this
    # migration, it isn't actually changing.
    op.add_column("review", sa.Column("head_sha", sa.String(length=40), nullable=True))
    op.create_index(
        "ix_review_repository_pr_head_sha",
        "review",
        ["repository_id", "pull_request_number", "head_sha"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_review_repository_pr_head_sha", table_name="review")
    op.drop_column("review", "head_sha")
