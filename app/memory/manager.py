import json
from collections.abc import Awaitable
from typing import Any, cast
from uuid import UUID

import redis.asyncio as redis

from app.core.ports.llm_client import EmbeddingClientPort
from app.core.ports.memory_chunk_repository import MemoryChunkRepositoryPort
from app.memory.retrieval import MemoryRetrieval

_SHORT_TERM_TTL_S = 3600


class MemoryManager:
    """Sole facade over short-term (Redis), episodic (Postgres —
    already written directly by `ReviewRepositoryPort`/
    `FindingRepositoryPort`/`FeedbackRepositoryPort` as each event
    happens, not duplicated here), and semantic (pgvector) memory
    (SPEC §11.3). `write_episodic` covers only the lightweight,
    best-effort event trail a component without direct repository access
    might want — the durable episodic record is the `review`/`finding`/
    `feedback` tables themselves."""

    def __init__(
        self,
        retrieval: MemoryRetrieval,
        embeddings: EmbeddingClientPort,
        chunk_repository: MemoryChunkRepositoryPort,
        redis_client: redis.Redis,
    ) -> None:
        self._retrieval = retrieval
        self._embeddings = embeddings
        self._chunks = chunk_repository
        self._redis = redis_client

    async def search_semantic(
        self, repository_id: UUID, query_embedding: list[float], top_k: int = 8
    ) -> list[dict[str, Any]]:
        chunks = await self._retrieval.search(repository_id, query_embedding, top_k)
        return [
            {
                "id": str(chunk.id),
                "chunk_type": chunk.chunk_type,
                "content": chunk.content,
                "source_ref": chunk.source_ref,
            }
            for chunk in chunks
        ]

    async def write_semantic(
        self, repository_id: UUID, chunk_type: str, content: str
    ) -> None:
        [embedding] = await self._embeddings.embed([content])
        await self._chunks.create(
            repository_id=repository_id,
            chunk_type=chunk_type,
            content=content,
            embedding=embedding,
        )

    async def read_short_term(self, review_id: UUID) -> dict[str, Any] | None:
        raw = await self._redis.get(f"review:{review_id}:state")
        return None if raw is None else dict(json.loads(raw))

    async def write_short_term(self, review_id: UUID, state: dict[str, Any]) -> None:
        await self._redis.set(
            f"review:{review_id}:state", json.dumps(state), ex=_SHORT_TERM_TTL_S
        )

    async def write_episodic(self, review_id: UUID, event: dict[str, Any]) -> None:
        # redis-py's shared sync/async stubs type `rpush` as returning a
        # bare `int | Awaitable[int]` regardless of client flavor — this
        # is the async client, so the return is always genuinely
        # awaitable; `cast` documents that instead of silencing the
        # checker with a blanket `type: ignore`.
        await cast(
            Awaitable[int],
            self._redis.rpush(f"review:{review_id}:episodic", json.dumps(event)),
        )
        await self._redis.expire(f"review:{review_id}:episodic", _SHORT_TERM_TTL_S)
