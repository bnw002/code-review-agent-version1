from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.finding import Finding, FindingCategory, FindingSeverity
from app.core.entities.repository import Repository
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.models.orm.user import UserORM
from app.repositories.finding_repository import SqlAlchemyFindingRepository
from app.repositories.repository_config_repository import (
    SqlAlchemyRepositoryConfigRepository,
)
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository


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
            status=ReviewStatus.COMPLETED,
            started_at=datetime.now(UTC),
        )
    )


def _finding(review_id: UUID, *, severity: FindingSeverity) -> Finding:
    return Finding(
        id=uuid4(),
        review_id=review_id,
        category=FindingCategory.SECURITY,
        severity=severity,
        file_path="app/foo.py",
        line_start=1,
        line_end=2,
        message="a problem",
        confidence_score=0.9,
        created_at=datetime.now(UTC),
    )


async def test_finding_repository_create_list_filter_and_count(
    session: AsyncSession,
) -> None:
    review = await _seed_review(session)
    repo = SqlAlchemyFindingRepository(session)

    created = await repo.create_many(
        [
            _finding(review.id, severity=FindingSeverity.HIGH),
            _finding(review.id, severity=FindingSeverity.LOW),
        ]
    )
    assert len(created) == 2
    assert all(f.id is not None for f in created)

    all_findings = await repo.list_for_review(review.id)
    assert len(all_findings) == 2

    high_only = await repo.list_for_review(review.id, severity="high")
    assert len(high_only) == 1
    assert high_only[0].severity == FindingSeverity.HIGH

    counts = await repo.count_for_reviews([review.id])
    assert counts == {review.id: 2}

    assert await repo.count_for_reviews([]) == {}


async def test_repository_config_repository_round_trips_all_setters(
    session: AsyncSession,
) -> None:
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
    repo = SqlAlchemyRepositoryConfigRepository(session)

    assert await repo.get(repository.id) is None

    await repo.set_enabled_engines(repository.id, ["security", "performance"])
    await repo.set_suppressions(repository.id, ["S105"])
    await repo.set_confidence_thresholds(repository.id, {"security": 0.6})
    await repo.set_custom_rules(
        repository.id, [{"id": "no-print", "pattern": "print(", "severity": "low"}]
    )

    config = await repo.get(repository.id)
    assert config is not None
    assert config.enabled_engines == ("security", "performance")
    assert config.suppressed_rule_ids == ("S105",)
    assert config.confidence_thresholds == {"security": 0.6}
    assert config.custom_rules == (
        {"id": "no-print", "pattern": "print(", "severity": "low"},
    )
