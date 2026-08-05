"""fix_memory_chunk_created_at_default

Revision ID: 3f9c1d2e4a6b
Revises: 8abea5aae65a
Create Date: 2026-08-04 20:05:00.000000

Real bug found while writing Epic P5's first actual writer of
`memory_chunk` (`SqlAlchemyMemoryChunkRepository.create`, CRA-P5-01):
the initial-schema migration created `created_at` as `NOT NULL` with
neither a Python-side nor a database-side default, unlike every other
table's `created_at` column. Nothing wrote to `memory_chunk` before this
iteration, so the gap was invisible until now — any insert that didn't
explicitly set `created_at` would raise a NOT NULL violation.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3f9c1d2e4a6b"
down_revision: str | None = "8abea5aae65a"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE memory_chunk ALTER COLUMN created_at SET DEFAULT now()")


def downgrade() -> None:
    op.execute("ALTER TABLE memory_chunk ALTER COLUMN created_at DROP DEFAULT")
