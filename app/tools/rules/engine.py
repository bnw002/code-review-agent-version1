from uuid import UUID

from app.core.entities.finding import Finding
from app.core.ports.repository_config_repository import RepositoryConfigRepositoryPort


class RulesEngine:
    """Deterministic suppression filtering (SPEC §11.3 Rule Engine,
    FR-AN-11). Custom-rule *evaluation* (FR-AN-12) is out of scope here —
    `custom_rules` is repository-configured data other review engines
    consult, not a second finding-producing pass this class runs itself,
    since SPEC doesn't specify a custom-rule execution grammar for v1."""

    def __init__(self, config_repository: RepositoryConfigRepositoryPort) -> None:
        self._repo = config_repository

    async def filter_suppressed(
        self, repository_id: UUID, findings: list[Finding]
    ) -> list[Finding]:
        config = await self._repo.get(repository_id)
        if config is None:
            return findings
        # A suppression whose rule_id matches nothing is a fail-open
        # no-op (SPEC §11.3 Rule Engine recovery strategy) — it simply
        # never matches any finding.rule_id below, not a config error.
        return [
            finding
            for finding in findings
            if finding.rule_id not in config.suppressed_rule_ids
        ]
