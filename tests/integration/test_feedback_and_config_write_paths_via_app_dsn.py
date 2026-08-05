from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.feedback import FeedbackAction
from app.core.entities.finding import Finding, FindingCategory, FindingSeverity
from app.core.entities.repository import Repository
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.models.orm.user import UserORM
from app.repositories.feedback_repository import SqlAlchemyFeedbackRepository
from app.repositories.finding_repository import SqlAlchemyFindingRepository
from app.repositories.repository_config_repository import (
    SqlAlchemyRepositoryConfigRepository,
)
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository

_SET_GUC = text("SELECT set_config('app.current_repository_id', :rid, true)")


async def _seed_repository_and_finding(
    admin_dsn: str,
) -> tuple[Repository, Finding, UUID]:
    engine = create_async_engine(admin_dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    unique = uuid4()
    try:
        async with sessionmaker() as session:
            repository = await SqlAlchemyRepositoryRepository(session).create(
                Repository(
                    id=uuid4(),
                    owner="acme",
                    name=f"widgets-{unique}",
                    default_branch="main",
                    installation_id="inst-1",
                    created_at=datetime.now(UTC),
                )
            )
            user_row = UserORM(
                email=f"actor-{unique}@example.com", display_name="Actor"
            )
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
            (finding,) = await SqlAlchemyFindingRepository(session).create_many(
                [
                    Finding(
                        id=uuid4(),
                        review_id=review.id,
                        category=FindingCategory.SECURITY,
                        severity=FindingSeverity.HIGH,
                        file_path="app/foo.py",
                        line_start=1,
                        line_end=2,
                        message="a problem",
                        confidence_score=0.9,
                        created_at=datetime.now(UTC),
                    )
                ]
            )
            return repository, finding, user_row.id
    finally:
        await engine.dispose()


async def test_feedback_append_works_via_app_dsn_after_caller_sets_guc_once() -> None:
    """Regression test for the same commit/refresh GUC-loss bug fixed in
    `SqlAlchemyReviewRepository.create` (Epic P7 load test finding),
    reproduced for `POST /findings/{id}/feedback`'s real write path:
    `get_finding_tenant_scoped_session` sets the GUC once, `is_local=true`,
    when the session opens; `append()`'s own `commit()` ended that
    transaction before its `refresh()` ran, and — since `feedback` has no
    `repository_id` column of its own to re-scope from — the fix has to
    look the tenant up via `finding_id` before commit, not just re-use an
    already-known parameter."""
    settings = get_settings()
    repository, finding, actor_id = await _seed_repository_and_finding(
        settings.database.dsn
    )

    engine = create_async_engine(settings.database.app_dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessionmaker() as session:
            await session.execute(_SET_GUC, {"rid": str(repository.id)})
            feedback = await SqlAlchemyFeedbackRepository(session).append(
                finding_id=finding.id,
                actor_id=actor_id,
                action=FeedbackAction.ACCEPT,
            )
            assert feedback.finding_id == finding.id
    finally:
        await engine.dispose()


async def test_repository_config_set_suppressions_works_via_app_dsn() -> None:
    """Same regression class as the two tests above, for
    `RepositoryConfigRepository`'s four setters: `_get_or_create_row`
    self-scopes correctly, but the setter's own `commit()` (persisting
    the new suppression list) still ended that transaction before
    `refresh()` ran."""
    settings = get_settings()
    admin_engine = create_async_engine(settings.database.dsn)
    admin_sessionmaker = async_sessionmaker(admin_engine, expire_on_commit=False)
    unique = uuid4()
    try:
        async with admin_sessionmaker() as admin_session:
            repository = await SqlAlchemyRepositoryRepository(admin_session).create(
                Repository(
                    id=uuid4(),
                    owner="acme",
                    name=f"widgets-{unique}",
                    default_branch="main",
                    installation_id="inst-1",
                    created_at=datetime.now(UTC),
                )
            )
    finally:
        await admin_engine.dispose()

    engine = create_async_engine(settings.database.app_dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessionmaker() as session:
            await session.execute(_SET_GUC, {"rid": str(repository.id)})
            config = await SqlAlchemyRepositoryConfigRepository(
                session
            ).set_suppressions(repository.id, ["S105"])
            assert config.suppressed_rule_ids == ("S105",)
    finally:
        await engine.dispose()
