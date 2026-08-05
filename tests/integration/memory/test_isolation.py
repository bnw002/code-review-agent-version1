from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.repository import Repository
from app.core.exceptions import MissingTenantScopeError
from app.memory.retrieval import MemoryRetrieval
from app.models.orm.memory_chunk import MemoryChunkORM
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository

_EMBEDDING = [0.1] * 1536


@pytest.fixture
async def admin_session() -> AsyncIterator[AsyncSession]:
    """Seeds fixtures via the migration/admin identity — bypasses RLS
    entirely (it's a genuine Postgres superuser, Epic P3's own finding),
    which is fine for arranging test data but never for the assertions
    themselves below."""
    engine = create_async_engine(get_settings().database.dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with sessionmaker() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def app_session() -> AsyncIterator[AsyncSession]:
    """The real, restricted `cra_app` role RLS is meant to protect
    against — no tenant GUC is set here; each test sets it explicitly (or
    deliberately doesn't, to prove the unscoped case)."""
    engine = create_async_engine(get_settings().database.app_dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with sessionmaker() as session:
        yield session
    await engine.dispose()


async def _seed_two_repositories_with_memory_chunks(
    admin_session: AsyncSession,
) -> tuple[UUID, UUID]:
    unique = uuid4()
    repo_repo = SqlAlchemyRepositoryRepository(admin_session)
    repo_a = await repo_repo.create(
        Repository(
            id=uuid4(),
            owner="acme",
            name=f"repo-a-{unique}",
            default_branch="main",
            installation_id="inst-1",
            created_at=datetime.now(UTC),
        )
    )
    repo_b = await repo_repo.create(
        Repository(
            id=uuid4(),
            owner="acme",
            name=f"repo-b-{unique}",
            default_branch="main",
            installation_id="inst-1",
            created_at=datetime.now(UTC),
        )
    )
    admin_session.add_all(
        [
            MemoryChunkORM(
                repository_id=repo_a.id,
                chunk_type="code_pattern",
                content="repo-a secret pattern",
                embedding=_EMBEDDING,
            ),
            MemoryChunkORM(
                repository_id=repo_b.id,
                chunk_type="code_pattern",
                content="repo-b pattern",
                embedding=_EMBEDDING,
            ),
        ]
    )
    await admin_session.commit()
    return repo_a.id, repo_b.id


async def test_repository_b_never_sees_repository_a_chunks_via_memory_retrieval(
    admin_session: AsyncSession, app_session: AsyncSession
) -> None:
    repo_a_id, repo_b_id = await _seed_two_repositories_with_memory_chunks(
        admin_session
    )
    await app_session.execute(
        text("SELECT set_config('app.current_repository_id', :rid, true)"),
        {"rid": str(repo_b_id)},
    )

    retrieval = MemoryRetrieval(app_session)
    results = await retrieval.search(repo_b_id, _EMBEDDING, top_k=50)

    assert len(results) >= 1
    assert all(chunk.repository_id == repo_b_id for chunk in results)
    assert not any(chunk.repository_id == repo_a_id for chunk in results)


async def test_unscoped_query_raises_before_any_query_runs(
    app_session: AsyncSession,
) -> None:
    retrieval = MemoryRetrieval(app_session)

    with pytest.raises(MissingTenantScopeError):
        await retrieval.search(None, _EMBEDDING, top_k=10)


async def test_rls_blocks_cross_tenant_read_even_with_raw_sql_naming_the_other_repo(
    admin_session: AsyncSession, app_session: AsyncSession
) -> None:
    """Defense-in-depth: even if application code forgot to filter by
    `repository_id` in its own WHERE clause, RLS (not the app layer)
    is what actually blocks the cross-tenant read (SPEC §16.9)."""
    repo_a_id, repo_b_id = await _seed_two_repositories_with_memory_chunks(
        admin_session
    )
    await app_session.execute(
        text("SELECT set_config('app.current_repository_id', :rid, true)"),
        {"rid": str(repo_b_id)},
    )

    result = await app_session.execute(
        text("SELECT * FROM memory_chunk WHERE repository_id = :a"),
        {"a": str(repo_a_id)},
    )

    assert result.fetchall() == []
