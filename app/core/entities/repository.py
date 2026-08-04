from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Repository:
    id: UUID
    owner: str
    name: str
    default_branch: str
    installation_id: str
    created_at: datetime
    languages: tuple[str, ...] = field(default_factory=tuple)
    status: str = "active"
