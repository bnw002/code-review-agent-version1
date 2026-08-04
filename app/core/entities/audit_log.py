from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuditLogEntry:
    id: UUID
    actor_id: UUID
    event_type: str
    created_at: datetime
    repository_id: UUID | None = None
    payload: dict[str, Any] = field(default_factory=dict)
