from collections.abc import AsyncIterator, Awaitable
from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

import pytest
import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.repository import Repository
from app.memory.manager import MemoryManager
from app.memory.retrieval import MemoryRetrieval
from app.repositories.memory_chunk_repository import SqlAlchemyMemoryChunkRepository
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository


class _FakeEmbeddingClient:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1] * 1536 for _ in texts]


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(get_settings().database.dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with sessionmaker() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def redis_client() -> AsyncIterator[redis.Redis]:
    client: redis.Redis = redis.Redis.from_url(get_settings().redis.dsn)
    yield client
    await client.aclose()


async def test_write_semantic_then_search_semantic_round_trips(
    session: AsyncSession, redis_client: redis.Redis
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
    manager = MemoryManager(
        MemoryRetrieval(session),
        _FakeEmbeddingClient(),
        SqlAlchemyMemoryChunkRepository(session),
        redis_client,
    )

    await manager.write_semantic(repository.id, "code_pattern", "a reusable pattern")
    results = await manager.search_semantic(repository.id, [0.1] * 1536, top_k=10)

    assert len(results) == 1
    assert results[0]["chunk_type"] == "code_pattern"
    assert results[0]["content"] == "a reusable pattern"


async def test_short_term_and_episodic_state_round_trip_through_redis(
    session: AsyncSession, redis_client: redis.Redis
) -> None:
    manager = MemoryManager(
        MemoryRetrieval(session),
        _FakeEmbeddingClient(),
        SqlAlchemyMemoryChunkRepository(session),
        redis_client,
    )
    review_id = uuid4()

    assert await manager.read_short_term(review_id) is None

    await manager.write_short_term(review_id, {"step": 1})
    assert await manager.read_short_term(review_id) == {"step": 1}

    await manager.write_episodic(review_id, {"event": "started"})
    await manager.write_episodic(review_id, {"event": "finding_raised"})

    raw_events = await cast(
        Awaitable[list[bytes]],
        redis_client.lrange(f"review:{review_id}:episodic", 0, -1),
    )
    assert len(raw_events) == 2
