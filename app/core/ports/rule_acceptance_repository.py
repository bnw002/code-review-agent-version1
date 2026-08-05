from typing import Protocol
from uuid import UUID

from app.core.entities.rule_acceptance_stat import RuleAcceptanceStat


class RuleAcceptanceRepositoryPort(Protocol):
    async def get_rate(self, repository_id: UUID, rule_id: str) -> float | None:
        """`None` when there is no recorded history yet (new repository
        or never-before-seen rule) — the caller (a review engine) omits
        `historical_acceptance_rate` entirely in that case, and
        `ConfidenceScorer` renormalizes across its remaining signals
        (SPEC §11.3 Confidence Scoring Engine recovery strategy)."""
        ...

    async def record_counts(
        self,
        repository_id: UUID,
        rule_id: str,
        *,
        accepted_count: int,
        rejected_count: int,
    ) -> RuleAcceptanceStat:
        """Overwrites the stored tally for this (repository_id, rule_id)
        pair — the Learning Pipeline recomputes counts from the recent
        feedback window each run rather than incrementing, so a stale
        `mute`/re-`edit`ed event never double-counts."""
        ...
