from typing import Protocol
from uuid import UUID

from app.core.entities.review import Review, ReviewStatus


class ReviewRepositoryPort(Protocol):
    async def create(self, review: Review) -> Review: ...

    async def get(self, review_id: UUID) -> Review | None: ...

    async def update_status(self, review_id: UUID, status: ReviewStatus) -> None: ...

    async def list_for_repository(self, repository_id: UUID) -> list[Review]: ...
