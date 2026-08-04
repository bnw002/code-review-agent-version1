from uuid import UUID

from uuid6 import uuid7 as _uuid7


def uuid7() -> UUID:
    """Time-ordered UUID (SPEC DB-02) — better index locality than uuid4
    for primary keys, while remaining non-sequential/non-guessable."""
    return _uuid7()
