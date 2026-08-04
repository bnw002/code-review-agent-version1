from typing import Protocol
from uuid import UUID

from app.core.entities.repository import Repository


class RepositoryRepositoryPort(Protocol):
    async def create(self, repository: Repository) -> Repository: ...

    async def get(self, repository_id: UUID) -> Repository | None: ...

    async def get_by_owner_and_name(
        self, owner: str, name: str
    ) -> Repository | None: ...

    async def list_all(self, *, search: str | None = None) -> list[Repository]: ...
