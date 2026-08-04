from typing import Protocol
from uuid import UUID

from app.core.entities.review import Review, ReviewStatus


class ReviewRepositoryPort(Protocol):
    async def create(self, review: Review) -> Review: ...

    async def get(self, review_id: UUID) -> Review | None: ...

    async def update_status(self, review_id: UUID, status: ReviewStatus) -> None: ...

    async def list_for_repository(self, repository_id: UUID) -> list[Review]: ...

    async def find_by_pr_head_sha(
        self, repository_id: UUID, pull_request_number: int, head_sha: str
    ) -> Review | None:
        """FR-CORE-01 idempotency: a webhook re-delivered for an
        already-reviewed commit is a no-op, not a duplicate review."""
        ...
