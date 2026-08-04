from typing import Any, Protocol
from uuid import UUID


class AuditLogPort(Protocol):
    async def record(
        self,
        *,
        actor_id: UUID,
        event_type: str,
        repository_id: UUID | None,
        payload: dict[str, Any],
    ) -> None: ...
