from typing import Protocol
from uuid import UUID


class MemoryChunkRepositoryPort(Protocol):
    async def create(
        self,
        *,
        repository_id: UUID,
        chunk_type: str,
        content: str,
        embedding: list[float],
        source_ref: str | None = None,
    ) -> None: ...
