from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class User:
    id: UUID
    email: str
    display_name: str
    created_at: datetime
    sso_subject: str | None = None
    is_platform_admin: bool = False
