from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RepositoryConfig:
    id: UUID
    repository_id: UUID
    version: int
    updated_at: datetime
    enabled_engines: tuple[str, ...] = field(default_factory=tuple)
    confidence_thresholds: dict[str, float] = field(default_factory=dict)
    suppressed_rule_ids: tuple[str, ...] = field(default_factory=tuple)
    custom_rules: dict[str, Any] = field(default_factory=dict)
