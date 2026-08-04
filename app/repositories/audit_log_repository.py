from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ports.audit_log import AuditLogPort
from app.models.orm.audit_log import AuditLogORM


class SqlAlchemyAuditLog(AuditLogPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(
        self,
        *,
        actor_id: UUID,
        event_type: str,
        repository_id: UUID | None,
        payload: dict[str, Any],
    ) -> None:
        self._session.add(
            AuditLogORM(
                actor_id=actor_id,
                event_type=event_type,
                repository_id=repository_id,
                payload=payload,
            )
        )
        await self._session.commit()
