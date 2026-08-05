from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.memory_chunk import MemoryChunk
from app.core.exceptions import MissingTenantScopeError
from app.models.orm.memory_chunk import MemoryChunkORM


def _to_entity(row: MemoryChunkORM) -> MemoryChunk:
    return MemoryChunk(
        id=row.id,
        repository_id=row.repository_id,
        chunk_type=row.chunk_type,
        content=row.content,
        embedding=tuple(row.embedding),
        created_at=row.created_at,
        source_ref=row.source_ref,
        use_count=row.use_count,
        last_used_at=row.last_used_at,
    )


class MemoryRetrieval:
    """SPEC §10.4: every retrieval call is mandatorily scoped by
    `repository_id` — there is no method here that accepts an unscoped
    query. This is the structural guard MEM-11's unit test targets, not a
    runtime check a call site could forget to make."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def search(
        self,
        repository_id: UUID | None,
        query_embedding: list[float],
        top_k: int,
        *,
        chunk_types: list[str] | None = None,
    ) -> list[MemoryChunk]:
        if repository_id is None:
            raise MissingTenantScopeError(
                "repository_id is required for memory retrieval"
            )

        stmt = (
            select(MemoryChunkORM)
            .where(MemoryChunkORM.repository_id == repository_id)
            .order_by(MemoryChunkORM.embedding.cosine_distance(query_embedding))
            .limit(top_k)
        )
        if chunk_types is not None:
            stmt = stmt.where(MemoryChunkORM.chunk_type.in_(chunk_types))

        result = await self._session.execute(stmt)
        return [_to_entity(row) for row in result.scalars()]
