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
    # A list of rule-definition objects (SPEC §15.4's literal PUT schema:
    # `[{"id":"no-print","pattern":"...","severity":"low"}]`), not a dict —
    # fixed here, the first time this field is actually exercised through
    # an API, from an earlier `dict[str, Any]` shape that never matched
    # SPEC's own documented request/response example.
    custom_rules: tuple[dict[str, Any], ...] = field(default_factory=tuple)
