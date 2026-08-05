from typing import Protocol
from uuid import UUID

from app.core.entities.finding import Finding


class FindingRepositoryPort(Protocol):
    async def create_many(self, findings: list[Finding]) -> list[Finding]: ...

    async def list_for_review(
        self,
        review_id: UUID,
        *,
        severity: str | None = None,
        category: str | None = None,
        status: str | None = None,
    ) -> list[Finding]: ...

    async def count_for_reviews(self, review_ids: list[UUID]) -> dict[UUID, int]:
        """Backs `GET /reviews`'s per-item `findings_count` (SPEC §15.4)
        without an N+1 query per row in the page."""
        ...
