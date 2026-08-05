from typing import Any

from pydantic import BaseModel

from app.core.entities.repository_config import RepositoryConfig


class RepositoryConfigRequest(BaseModel):
    enabled_engines: list[str] | None = None
    confidence_thresholds: dict[str, float] | None = None
    suppressions: list[str] | None = None
    custom_rules: list[dict[str, Any]] | None = None


class RepositoryConfigResponse(BaseModel):
    enabled_engines: list[str]
    confidence_thresholds: dict[str, float]
    suppressions: list[str]
    custom_rules: list[dict[str, Any]]

    @classmethod
    def from_entity(cls, config: RepositoryConfig) -> "RepositoryConfigResponse":
        return cls(
            enabled_engines=list(config.enabled_engines),
            confidence_thresholds=dict(config.confidence_thresholds),
            suppressions=list(config.suppressed_rule_ids),
            custom_rules=list(config.custom_rules),
        )
