from typing import Any, Protocol
from uuid import UUID

from app.core.entities.repository_config import RepositoryConfig


class RepositoryConfigRepositoryPort(Protocol):
    async def get(self, repository_id: UUID) -> RepositoryConfig | None: ...

    async def set_suppressions(
        self, repository_id: UUID, suppressed_rule_ids: list[str]
    ) -> RepositoryConfig: ...

    async def set_custom_rules(
        self, repository_id: UUID, custom_rules: list[dict[str, Any]]
    ) -> RepositoryConfig: ...

    async def set_enabled_engines(
        self, repository_id: UUID, enabled_engines: list[str]
    ) -> RepositoryConfig: ...

    async def set_confidence_thresholds(
        self, repository_id: UUID, confidence_thresholds: dict[str, float]
    ) -> RepositoryConfig: ...
