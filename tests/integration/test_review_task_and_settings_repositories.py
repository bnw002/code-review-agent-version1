from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.repository import Repository
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.entities.review_task import TaskStatus
from app.models.orm.user import UserORM
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository
from app.repositories.review_task_repository import SqlAlchemyReviewTaskRepository
from app.repositories.settings_repository import SqlAlchemySettingsRepository


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(get_settings().database.dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with sessionmaker() as session:
        yield session
    await engine.dispose()


async def _seed_review(session: AsyncSession) -> Review:
    repository = await SqlAlchemyRepositoryRepository(session).create(
        Repository(
            id=uuid4(),
            owner="acme",
            name=f"widgets-{uuid4()}",
            default_branch="main",
            installation_id="inst-1",
            created_at=datetime.now(UTC),
        )
    )
    user_row = UserORM(email=f"actor-{uuid4()}@example.com", display_name="Actor")
    session.add(user_row)
    await session.commit()
    await session.refresh(user_row)
    return await SqlAlchemyReviewRepository(session).create(
        Review(
            id=uuid4(),
            repository_id=repository.id,
            requested_by=user_row.id,
            target_type=ReviewTargetType.PULL_REQUEST,
            status=ReviewStatus.QUEUED,
            started_at=datetime.now(UTC),
        )
    )


async def test_review_task_create_and_mark_lifecycle(session: AsyncSession) -> None:
    review = await _seed_review(session)
    repo = SqlAlchemyReviewTaskRepository(session)

    security_task = await repo.create(review.id, "security")
    performance_task = await repo.create(review.id, "performance")
    assert security_task.status == TaskStatus.PENDING

    await repo.mark_running(security_task.id)
    await repo.mark_completed(security_task.id)
    await repo.mark_failed(performance_task.id)

    tasks = await repo.list_for_review(review.id)
    by_engine = {t.engine_id: t for t in tasks}
    assert by_engine["security"].status == TaskStatus.COMPLETED
    assert by_engine["security"].completed_at is not None
    assert by_engine["performance"].status == TaskStatus.FAILED


async def test_review_task_mark_on_unknown_id_is_a_safe_no_op(
    session: AsyncSession,
) -> None:
    repo = SqlAlchemyReviewTaskRepository(session)
    await repo.mark_completed(uuid4())  # must not raise


async def test_settings_repository_set_global_round_trips_and_merges(
    session: AsyncSession,
) -> None:
    # Global settings are a single, non-repository-scoped row — unlike
    # every other fixture in this file, a fresh UUID can't isolate this
    # test from others touching the same row, so assertions only check
    # the specific keys this test itself writes, never the full dict.
    repo = SqlAlchemySettingsRepository(session)
    unique_model = f"gpt-4-test-{uuid4()}"

    await repo.set_global(
        {"llm_provider": "openai-compatible", "llm_model": unique_model}
    )
    stored = await repo.get_global()
    assert stored["llm_provider"] == "openai-compatible"
    assert stored["llm_model"] == unique_model

    # A second call merges rather than replacing wholesale.
    await repo.set_global({"notifications_enabled": False})
    merged = await repo.get_global()
    assert merged["llm_model"] == unique_model
    assert merged["notifications_enabled"] is False
