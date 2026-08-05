"""Seeds the 50 repositories SPEC §23.8's load-test scale target names
("50 repos, 10 concurrent PR reviews") before `locustfile.py` runs.
Idempotent: safe to re-run, skips repositories that already exist.

Usage: `uv run python tests/load/seed_repositories.py`
"""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.repository import Repository
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository

REPO_COUNT = 50
OWNER = "loadtest-org"


def repo_name(index: int) -> str:
    return f"loadtest-repo-{index}"


async def main() -> None:
    engine = create_async_engine(get_settings().database.dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    created = 0
    async with sessionmaker() as session:
        repo = SqlAlchemyRepositoryRepository(session)
        for i in range(REPO_COUNT):
            name = repo_name(i)
            if await repo.get_by_owner_and_name(OWNER, name) is not None:
                continue
            await repo.create(
                Repository(
                    id=uuid4(),  # SqlAlchemyRepositoryRepository.create() ignores this
                    owner=OWNER,
                    name=name,
                    default_branch="main",
                    installation_id=f"loadtest-install-{i}",
                    created_at=datetime.now(UTC),
                )
            )
            created += 1
    await engine.dispose()
    print(
        f"seeded {created} new repositories ({REPO_COUNT} total target, "
        f"owner={OWNER})"
    )


if __name__ == "__main__":
    asyncio.run(main())
