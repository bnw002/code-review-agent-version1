from typing import Protocol
from uuid import UUID

from app.core.entities.review_task import ReviewTask


class ReviewTaskRepositoryPort(Protocol):
    """Persists one row per per-engine task within a review (SPEC §16.3
    `review_task`) — the data source `GET /reviews/{id}`'s `progress`
    field reads back (SPEC §15.4), distinct from the live WebSocket feed
    (`EventPublisherPort`), which is transient and has nothing to answer
    a plain GET/poll with once a message has already gone by."""

    async def create(self, review_id: UUID, engine_id: str) -> ReviewTask: ...

    async def mark_running(self, task_id: UUID) -> None: ...

    async def mark_completed(self, task_id: UUID) -> None: ...

    async def mark_failed(self, task_id: UUID) -> None: ...

    async def list_for_review(self, review_id: UUID) -> list[ReviewTask]: ...
