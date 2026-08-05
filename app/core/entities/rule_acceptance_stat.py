from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RuleAcceptanceStat:
    """Learning Pipeline's persisted output (SPEC §11.3 Feedback Collector
    / Learning Pipeline): a per-(repository_id, rule_id) accept/reject
    tally the `ConfidenceScorer`'s `historical_acceptance_rate` signal is
    read from at review time (SPEC §9.6, §11.3 "Constructor deps:
    MemoryRepositoryPort (historical acceptance lookup)" — realized here
    as a dedicated repository rather than a ConfidenceScorer constructor
    dependency, consistent with this project's own Phase 1 decision to
    keep the scorer a pure function; see the Development Process Report's
    Iteration 4 confidence-scorer divergence note)."""

    id: UUID
    repository_id: UUID
    rule_id: str
    accepted_count: int
    rejected_count: int
    updated_at: datetime

    @property
    def acceptance_rate(self) -> float | None:
        total = self.accepted_count + self.rejected_count
        return None if total == 0 else self.accepted_count / total
