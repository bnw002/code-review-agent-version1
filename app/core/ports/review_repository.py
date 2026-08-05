from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.core.entities.review import Review, ReviewStatus


class ReviewRepositoryPort(Protocol):
    async def create(self, review: Review) -> Review: ...

    async def get(self, review_id: UUID) -> Review | None: ...

    async def update_status(self, review_id: UUID, status: ReviewStatus) -> None: ...

    async def list_for_repository(self, repository_id: UUID) -> list[Review]: ...

    async def list_filtered(
        self,
        repository_id: UUID,
        *,
        branch: str | None = None,
        status: str | None = None,
        started_from: datetime | None = None,
        started_to: datetime | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[Review], int]:
        """Paginated, filtered listing for `GET /reviews` (SPEC §15.4,
        Epic P6). Returns `(items, total)` — `total` is the filtered
        count, not `len(items)`, so the dashboard can render pagination
        controls without a second round-trip."""
        ...

    async def find_by_pr_head_sha(
        self, repository_id: UUID, pull_request_number: int, head_sha: str
    ) -> Review | None:
        """FR-CORE-01 idempotency: a webhook re-delivered for an
        already-reviewed commit is a no-op, not a duplicate review."""
        ...
