from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.feedback import FeedbackAction
from app.core.entities.repository import Repository
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.models.orm.feedback import FeedbackORM
from app.models.orm.finding import FindingORM
from app.models.orm.user import UserORM
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository
from app.services.stats_service import StatsService


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(get_settings().database.dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with sessionmaker() as session:
        yield session
    await engine.dispose()


async def _seed_repository_with_review(
    session: AsyncSession,
) -> tuple[Repository, Review]:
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
    review = await SqlAlchemyReviewRepository(session).create(
        Review(
            id=uuid4(),
            repository_id=repository.id,
            requested_by=user_row.id,
            target_type=ReviewTargetType.PULL_REQUEST,
            status=ReviewStatus.COMPLETED,
            started_at=datetime.now(UTC),
        )
    )
    return repository, review


async def test_compute_returns_zero_state_for_repository_with_no_findings(
    session: AsyncSession,
) -> None:
    repository = await SqlAlchemyRepositoryRepository(session).create(
        Repository(
            id=uuid4(),
            owner="acme",
            name=f"empty-{uuid4()}",
            default_branch="main",
            installation_id="inst-1",
            created_at=datetime.now(UTC),
        )
    )

    stats = await StatsService(session).compute(repository.id, window_days=90)

    assert stats["findings_by_category"] == {}
    assert stats["acceptance_rate"] is None
    assert stats["window_days"] == 90


async def test_compute_aggregates_findings_by_category_and_acceptance_rate(
    session: AsyncSession,
) -> None:
    repository, review = await _seed_repository_with_review(session)
    actor_row = UserORM(
        email=f"reviewer-{uuid4()}@example.com", display_name="Reviewer"
    )
    session.add(actor_row)
    await session.commit()
    await session.refresh(actor_row)

    security_finding = FindingORM(
        review_id=review.id,
        category="security",
        severity="high",
        message="m1",
        file_path="a.py",
        line_start=1,
        line_end=1,
        confidence=0.9,
    )
    performance_finding = FindingORM(
        review_id=review.id,
        category="performance",
        severity="medium",
        message="m2",
        file_path="b.py",
        line_start=1,
        line_end=1,
        confidence=0.8,
    )
    session.add_all([security_finding, performance_finding])
    await session.commit()
    await session.refresh(security_finding)
    await session.refresh(performance_finding)

    session.add_all(
        [
            FeedbackORM(
                finding_id=security_finding.id,
                actor_id=actor_row.id,
                action=FeedbackAction.ACCEPT,
            ),
            FeedbackORM(
                finding_id=security_finding.id,
                actor_id=actor_row.id,
                action=FeedbackAction.ACCEPT,
            ),
            FeedbackORM(
                finding_id=performance_finding.id,
                actor_id=actor_row.id,
                action=FeedbackAction.REJECT,
            ),
        ]
    )
    await session.commit()

    stats = await StatsService(session).compute(repository.id, window_days=90)

    assert stats["findings_by_category"] == {"security": 1, "performance": 1}
    assert stats["acceptance_rate"] == 2 / 3
