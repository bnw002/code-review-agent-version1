from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID


@dataclass(frozen=True, slots=True)
class FeatureFlagOverride:
    id: UUID
    flag_key: str
    value: Any
    updated_at: datetime
    repository_id: UUID | None = None
