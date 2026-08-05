from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import text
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


async def test_review_get_works_via_app_dsn_after_worker_sets_guc() -> None:
    """Regression test for a real, previously-invisible bug: `review` is
    FORCE ROW LEVEL SECURITY'd, and `app/worker.py`'s `run_pr_review`
    calls `review_repository.get(review_id)`/`update_status(review_id)`
    with no `repository_id` parameter of their own to self-scope from —
    confirmed directly that querying `review` via the real, non-superuser
    `app_dsn` connection with no GUC ever set raised `unrecognized
    configuration parameter` outright (every other test in this file uses
    the admin `.dsn` role, which bypasses RLS unconditionally and would
    never have caught this). Fixed by threading `repository_id` through
    the arq job payload and setting the GUC once, session-scoped, at the
    top of `run_pr_review` — this test reproduces exactly that sequence
    directly against the real `app_dsn` role."""
    admin_engine = create_async_engine(get_settings().database.dsn)
    admin_sessionmaker = async_sessionmaker(admin_engine, expire_on_commit=False)
    unique = uuid4()
    try:
        async with admin_sessionmaker() as admin_session:
            repo_repo = SqlAlchemyRepositoryRepository(admin_session)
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
            user_row = UserORM(
                email=f"actor-{unique}@example.com", display_name="Actor"
            )
            admin_session.add(user_row)
            await admin_session.commit()
            await admin_session.refresh(user_row)

            review_repo = SqlAlchemyReviewRepository(admin_session)
            review = await review_repo.create(
                Review(
                    id=uuid4(),
                    repository_id=repository.id,
                    requested_by=user_row.id,
                    target_type=ReviewTargetType.PULL_REQUEST,
                    status=ReviewStatus.QUEUED,
                    started_at=datetime.now(UTC),
                )
            )
    finally:
        await admin_engine.dispose()

    app_engine = create_async_engine(get_settings().database.app_dsn)
    app_sessionmaker = async_sessionmaker(app_engine, expire_on_commit=False)
    try:
        async with app_sessionmaker() as app_session:
            # Mirrors `run_pr_review`'s own first statement — session-scoped
            # (is_local=false), set once, before any repository is built.
            await app_session.execute(
                text("SELECT set_config('app.current_repository_id', :rid, false)"),
                {"rid": str(repository.id)},
            )
            worker_review_repo = SqlAlchemyReviewRepository(app_session)

            fetched = await worker_review_repo.get(review.id)
            assert fetched is not None
            assert fetched.id == review.id

            await worker_review_repo.update_status(review.id, ReviewStatus.COMPLETED)
            after_update = await worker_review_repo.get(review.id)
            assert after_update is not None
            assert after_update.status == ReviewStatus.COMPLETED
    finally:
        await app_engine.dispose()


async def test_review_create_works_via_app_dsn_with_no_prior_guc() -> None:
    """Regression test for a real bug found by Epic P7's load test: the
    GitHub webhook handler creates a `Review` via a fresh, `is_local=true`
    `app_dsn` session (`app/api/deps.py::get_session`, no GUC set by any
    caller) — `create()`'s own `commit()` ends the transaction its
    self-set GUC was scoped to, so the immediately-following `refresh()`
    ran its SELECT with the GUC gone, and the lenient RLS policy
    (migration 603c5d294a45) silently hid the just-inserted row instead
    of crashing, raising `sqlalchemy.exc.InvalidRequestError: Could not
    refresh instance`. Reproduced directly via a real POST through the
    running `api` container before the fix; fixed by re-applying the GUC
    after `commit()`, right before `refresh()`."""
    admin_engine = create_async_engine(get_settings().database.dsn)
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
            user_row = UserORM(
                email=f"actor-{unique}@example.com", display_name="Actor"
            )
            admin_session.add(user_row)
            await admin_session.commit()
            await admin_session.refresh(user_row)
    finally:
        await admin_engine.dispose()

    app_engine = create_async_engine(get_settings().database.app_dsn)
    app_sessionmaker = async_sessionmaker(app_engine, expire_on_commit=False)
    try:
        async with app_sessionmaker() as app_session:
            # No GUC set here at all — mirrors `deps.get_session`'s fresh
            # session exactly as the webhook handler receives it.
            review = await SqlAlchemyReviewRepository(app_session).create(
                Review(
                    id=uuid4(),
                    repository_id=repository.id,
                    requested_by=user_row.id,
                    target_type=ReviewTargetType.PULL_REQUEST,
                    status=ReviewStatus.QUEUED,
                    started_at=datetime.now(UTC),
                )
            )
            assert review.repository_id == repository.id
    finally:
        await app_engine.dispose()
