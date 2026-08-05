from dataclasses import dataclass
from uuid import UUID

from app.core.entities.feedback import FeedbackAction
from app.core.ports.feedback_repository import FeedbackRepositoryPort
from app.core.ports.rule_acceptance_repository import RuleAcceptanceRepositoryPort


@dataclass(frozen=True, slots=True)
class LearningRunResult:
    rules_updated: int


class LearningJob:
    """Turns accumulated feedback into the persisted signal
    `ConfidenceScorer` reads back as `historical_acceptance_rate` (SPEC
    §11.3 Learning Pipeline). Only `EDIT`/`MUTE` feedback is excluded from
    the accept/reject tally — an edit doesn't cleanly mean "the original
    finding was right or wrong" and a mute is a suppression preference,
    not a correctness judgement — a deliberate, documented narrowing of
    the reference's un-scoped design."""

    def __init__(
        self,
        feedback_repository: FeedbackRepositoryPort,
        rule_acceptance_repository: RuleAcceptanceRepositoryPort,
    ) -> None:
        self._feedback = feedback_repository
        self._rule_acceptance = rule_acceptance_repository

    async def run_for_pattern(self, repository_id: UUID, rule_id: str) -> None:
        events = await self._feedback.recent_for_rule(repository_id, rule_id, limit=100)
        accepted_count = sum(1 for e in events if e.action == FeedbackAction.ACCEPT)
        rejected_count = sum(1 for e in events if e.action == FeedbackAction.REJECT)
        await self._rule_acceptance.record_counts(
            repository_id,
            rule_id,
            accepted_count=accepted_count,
            rejected_count=rejected_count,
        )

    async def run(self, repository_id: UUID, rule_ids: list[str]) -> LearningRunResult:
        """Scheduled entry point (SPEC §11.3 — `app/scheduler.py` wires
        this nightly once Epic P8's scheduler process replaces the
        Phase-1 keep-alive placeholder; not yet wired as of Epic P5,
        since `rule_ids` must come from a query this iteration doesn't
        add — recorded as remaining work, not silently skipped)."""
        for rule_id in rule_ids:
            await self.run_for_pattern(repository_id, rule_id)
        return LearningRunResult(rules_updated=len(rule_ids))
