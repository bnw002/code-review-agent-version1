from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.repository import Repository
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.models.orm.user import UserORM
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(get_settings().database.dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with sessionmaker() as session:
        yield session
    await engine.dispose()


async def test_repository_create_get_and_lookup_by_owner_name(
    session: AsyncSession,
) -> None:
    repo_repo = SqlAlchemyRepositoryRepository(session)
    unique = uuid4()

    created = await repo_repo.create(
        Repository(
            id=uuid4(),
            owner=f"acme-{unique}",
            name="widgets",
            default_branch="main",
            installation_id="inst-1",
            created_at=datetime.now(UTC),
        )
    )

    fetched = await repo_repo.get(created.id)
    by_owner_name = await repo_repo.get_by_owner_and_name(f"acme-{unique}", "widgets")

    assert fetched is not None
    assert fetched.id == created.id
    assert by_owner_name is not None
    assert by_owner_name.id == created.id
    assert (
        await repo_repo.get_by_owner_and_name(f"acme-{unique}", "nonexistent") is None
    )


async def test_repository_list_all_with_search_filter(session: AsyncSession) -> None:
    repo_repo = SqlAlchemyRepositoryRepository(session)
    unique = uuid4()
    await repo_repo.create(
        Repository(
            id=uuid4(),
            owner="acme",
            name=f"findme-{unique}",
            default_branch="main",
            installation_id="inst-1",
            created_at=datetime.now(UTC),
        )
    )

    results = await repo_repo.list_all(search=f"findme-{unique}")

    assert len(results) == 1
    assert results[0].name == f"findme-{unique}"


async def test_review_create_get_update_status_and_find_by_pr_head_sha(
    session: AsyncSession,
) -> None:
    repo_repo = SqlAlchemyRepositoryRepository(session)
    review_repo = SqlAlchemyReviewRepository(session)
    unique = uuid4()

    repository = await repo_repo.create(
        Repository(
            id=uuid4(),
            owner="acme",
            name=f"widgets-{unique}",
            default_branch="main",
            installation_id="inst-1",
            created_at=datetime.now(UTC),
        )
    )
    # requested_by must reference a real user row (FK) — create one
    # directly via the same session to keep this test self-contained.
    user_row = UserORM(email=f"actor-{unique}@example.com", display_name="Actor")
    session.add(user_row)
    await session.commit()
    await session.refresh(user_row)

    review = await review_repo.create(
        Review(
            id=uuid4(),
            repository_id=repository.id,
            requested_by=user_row.id,
            target_type=ReviewTargetType.PULL_REQUEST,
            status=ReviewStatus.QUEUED,
            started_at=datetime.now(UTC),
            pull_request_number=42,
            branch="feature",
            head_sha="a" * 40,
        )
    )

    fetched = await review_repo.get(review.id)
    assert fetched is not None
    assert fetched.status == ReviewStatus.QUEUED

    await review_repo.update_status(review.id, ReviewStatus.COMPLETED)
    after_update = await review_repo.get(review.id)
    assert after_update is not None
    assert after_update.status == ReviewStatus.COMPLETED

    found = await review_repo.find_by_pr_head_sha(repository.id, 42, "a" * 40)
    assert found is not None
    assert found.id == review.id

    assert await review_repo.find_by_pr_head_sha(repository.id, 42, "b" * 40) is None

    listed = await review_repo.list_for_repository(repository.id)
    assert [r.id for r in listed] == [review.id]
