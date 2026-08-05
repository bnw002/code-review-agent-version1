from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ports.memory_chunk_repository import MemoryChunkRepositoryPort
from app.models.orm.memory_chunk import MemoryChunkORM


class SqlAlchemyMemoryChunkRepository(MemoryChunkRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        repository_id: UUID,
        chunk_type: str,
        content: str,
        embedding: list[float],
        source_ref: str | None = None,
    ) -> None:
        self._session.add(
            MemoryChunkORM(
                repository_id=repository_id,
                chunk_type=chunk_type,
                content=content,
                embedding=embedding,
                source_ref=source_ref,
            )
        )
        await self._session.commit()
