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
