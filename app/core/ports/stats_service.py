from typing import Any, Protocol
from uuid import UUID


class StatsServicePort(Protocol):
    async def compute(
        self, repository_id: UUID, *, window_days: int
    ) -> dict[str, Any]: ...
