from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.feedback import FeedbackAction
from app.core.entities.repository import Repository
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.models.orm.finding import FindingORM
from app.models.orm.user import UserORM
from app.repositories.feedback_repository import SqlAlchemyFeedbackRepository
from app.repositories.memory_chunk_repository import SqlAlchemyMemoryChunkRepository
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository
from app.repositories.rule_acceptance_repository import (
    SqlAlchemyRuleAcceptanceRepository,
)

_EMBEDDING = [0.1] * 1536


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    """Uses the admin `.dsn` identity — consistent with this project's
    other repository-level integration tests (e.g.
    `test_review_and_repository_repositories.py`), which exercise CRUD
    correctness against the real schema/constraints; real-connection RLS
    enforcement itself is covered separately by
    `tests/integration/memory/test_isolation.py` and the `app_dsn`
    regression tests in `test_user_repository.py`/
    `test_review_and_repository_repositories.py`."""
    engine = create_async_engine(get_settings().database.dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with sessionmaker() as session:
        yield session
    await engine.dispose()


async def _seed_repository(session: AsyncSession) -> Repository:
    return await SqlAlchemyRepositoryRepository(session).create(
        Repository(
            id=uuid4(),
            owner="acme",
            name=f"widgets-{uuid4()}",
            default_branch="main",
            installation_id="inst-1",
            created_at=datetime.now(UTC),
        )
    )


async def _seed_finding_with_rule(
    session: AsyncSession, repository_id: UUID, rule_id: str
) -> tuple[UUID, UUID]:
    user_row = UserORM(email=f"actor-{uuid4()}@example.com", display_name="Actor")
    session.add(user_row)
    await session.commit()
    await session.refresh(user_row)

    review = await SqlAlchemyReviewRepository(session).create(
        Review(
            id=uuid4(),
            repository_id=repository_id,
            requested_by=user_row.id,
            target_type=ReviewTargetType.PULL_REQUEST,
            status=ReviewStatus.QUEUED,
            started_at=datetime.now(UTC),
        )
    )
    finding_row = FindingORM(
        review_id=review.id,
        category="security",
        severity="high",
        message="a problem",
        file_path="app/foo.py",
        line_start=1,
        line_end=2,
        confidence=0.9,
        rule_id=rule_id,
    )
    session.add(finding_row)
    await session.commit()
    await session.refresh(finding_row)
    return finding_row.id, review.id


async def test_feedback_append_and_recent_for_rule_round_trip(
    session: AsyncSession,
) -> None:
    repository = await _seed_repository(session)
    rule_id = f"rule-{uuid4()}"
    finding_id, _ = await _seed_finding_with_rule(session, repository.id, rule_id)
    feedback_repo = SqlAlchemyFeedbackRepository(session)
    actor_row = UserORM(
        email=f"reviewer-{uuid4()}@example.com", display_name="Reviewer"
    )
    session.add(actor_row)
    await session.commit()
    await session.refresh(actor_row)
    actor_id = actor_row.id

    await feedback_repo.append(
        finding_id=finding_id, actor_id=actor_id, action=FeedbackAction.REJECT
    )
    await feedback_repo.append(
        finding_id=finding_id, actor_id=actor_id, action=FeedbackAction.REJECT
    )

    events = await feedback_repo.recent_for_rule(repository.id, rule_id)

    assert len(events) == 2
    assert all(e.action == FeedbackAction.REJECT for e in events)

    # Scoped by repository_id too, not just rule_id (a different repository
    # with a finding using the SAME rule_id must never see these events).
    other_repository = await _seed_repository(session)
    assert await feedback_repo.recent_for_rule(other_repository.id, rule_id) == []


async def test_rule_acceptance_repository_record_and_read_back(
    session: AsyncSession,
) -> None:
    repository = await _seed_repository(session)
    rule_id = f"rule-{uuid4()}"
    repo = SqlAlchemyRuleAcceptanceRepository(session)

    assert await repo.get_rate(repository.id, rule_id) is None

    await repo.record_counts(repository.id, rule_id, accepted_count=2, rejected_count=8)

    assert await repo.get_rate(repository.id, rule_id) == 0.2

    # A second run overwrites (recomputes), not increments.
    await repo.record_counts(repository.id, rule_id, accepted_count=5, rejected_count=5)
    assert await repo.get_rate(repository.id, rule_id) == 0.5


async def test_memory_chunk_repository_create_persists_a_row(
    session: AsyncSession,
) -> None:
    repository = await _seed_repository(session)
    chunk_repo = SqlAlchemyMemoryChunkRepository(session)

    # Succeeds against the real schema (including `created_at`'s
    # now-fixed server default, migration 3f9c1d2e4a6b) — not raising is
    # the assertion.
    await chunk_repo.create(
        repository_id=repository.id,
        chunk_type="code_pattern",
        content="a reusable pattern",
        embedding=_EMBEDDING,
    )
