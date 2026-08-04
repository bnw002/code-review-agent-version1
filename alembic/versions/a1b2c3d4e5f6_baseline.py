"""baseline

Revision ID: a1b2c3d4e5f6
Revises:
Create Date: 2026-08-04 00:00:00.000000

"""

from collections.abc import Sequence

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = None
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    pass  # no schema yet — first real migration is CRA-P2-02


def downgrade() -> None:
    pass
