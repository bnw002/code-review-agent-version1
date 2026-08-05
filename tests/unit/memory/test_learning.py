from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.core.entities.feedback import Feedback, FeedbackAction
from app.core.entities.rule_acceptance_stat import RuleAcceptanceStat
from app.memory.learning import LearningJob
from app.tools.confidence.scorer import ConfidenceScorer

_RULE_ID = "SEC-SQL-INJECTION"


class _FakeFeedbackRepository:
    def __init__(self, events: list[Feedback]) -> None:
        self._events = events

    async def append(self, **kwargs: object) -> Feedback:
        raise NotImplementedError

    async def recent_for_rule(
        self, repository_id: UUID, rule_id: str, *, limit: int = 100
    ) -> list[Feedback]:
        return self._events


class _FakeRuleAcceptanceRepository:
    def __init__(self) -> None:
        self.stats: dict[tuple[UUID, str], RuleAcceptanceStat] = {}

    async def get_rate(self, repository_id: UUID, rule_id: str) -> float | None:
        stat = self.stats.get((repository_id, rule_id))
        return None if stat is None else stat.acceptance_rate

    async def record_counts(
        self,
        repository_id: UUID,
        rule_id: str,
        *,
        accepted_count: int,
        rejected_count: int,
    ) -> RuleAcceptanceStat:
        stat = RuleAcceptanceStat(
            id=uuid4(),
            repository_id=repository_id,
            rule_id=rule_id,
            accepted_count=accepted_count,
            rejected_count=rejected_count,
            updated_at=datetime.now(UTC),
        )
        self.stats[(repository_id, rule_id)] = stat
        return stat


def _feedback_event(action: FeedbackAction) -> Feedback:
    return Feedback(
        id=uuid4(),
        finding_id=uuid4(),
        actor_id=uuid4(),
        action=action,
        created_at=datetime.now(UTC),
    )


async def test_ten_rejects_measurably_lowers_confidence_scorer_output() -> None:
    """Plan CRA-P5-04's literal acceptance criterion: a scripted
    before/after test shows 10 reject feedback events measurably lower
    ConfidenceScorer output for the same pattern."""
    repository_id = uuid4()
    rule_acceptance = _FakeRuleAcceptanceRepository()
    scorer = ConfidenceScorer()

    score_before = scorer.score(
        llm_self_reported_confidence=0.9,
        static_analysis_agrees=True,
        historical_acceptance_rate=await rule_acceptance.get_rate(
            repository_id, _RULE_ID
        ),
    )

    ten_rejects = [_feedback_event(FeedbackAction.REJECT) for _ in range(10)]
    job = LearningJob(_FakeFeedbackRepository(ten_rejects), rule_acceptance)
    await job.run_for_pattern(repository_id, _RULE_ID)

    score_after = scorer.score(
        llm_self_reported_confidence=0.9,
        static_analysis_agrees=True,
        historical_acceptance_rate=await rule_acceptance.get_rate(
            repository_id, _RULE_ID
        ),
    )

    assert score_after < score_before


async def test_run_for_pattern_ignores_edit_and_mute_actions() -> None:
    repository_id = uuid4()
    rule_acceptance = _FakeRuleAcceptanceRepository()
    events = [
        _feedback_event(FeedbackAction.ACCEPT),
        _feedback_event(FeedbackAction.EDIT),
        _feedback_event(FeedbackAction.MUTE),
    ]
    job = LearningJob(_FakeFeedbackRepository(events), rule_acceptance)

    await job.run_for_pattern(repository_id, _RULE_ID)

    stat = rule_acceptance.stats[(repository_id, _RULE_ID)]
    assert stat.accepted_count == 1
    assert stat.rejected_count == 0


async def test_run_iterates_all_given_rule_ids() -> None:
    repository_id = uuid4()
    rule_acceptance = _FakeRuleAcceptanceRepository()
    job = LearningJob(_FakeFeedbackRepository([]), rule_acceptance)

    result = await job.run(repository_id, ["RULE-A", "RULE-B"])

    assert result.rules_updated == 2
    assert (repository_id, "RULE-A") in rule_acceptance.stats
    assert (repository_id, "RULE-B") in rule_acceptance.stats
