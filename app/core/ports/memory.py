from typing import Any, Protocol
from uuid import UUID


class MemoryManagerPort(Protocol):
    """Sole facade over short-term/episodic/semantic memory (SPEC §11.3) —
    no other component may touch memory storage directly."""

    async def search_semantic(
        self, repository_id: UUID, query_embedding: list[float], top_k: int
    ) -> list[dict[str, Any]]: ...

    async def write_semantic(
        self, repository_id: UUID, chunk_type: str, content: str
    ) -> None: ...

    async def read_short_term(self, review_id: UUID) -> dict[str, Any] | None: ...

    async def write_short_term(
        self, review_id: UUID, state: dict[str, Any]
    ) -> None: ...

    async def write_episodic(self, review_id: UUID, event: dict[str, Any]) -> None: ...
