from uuid import UUID, uuid4

import pytest

from app.core.exceptions import CostBudgetExceededError
from app.core.ports.llm_client import LLMClientPort, LLMResponse
from app.tools.cost.guard import CostGuard
from app.tools.llm.logging_client import LoggingLLMClient


def test_record_and_check_raises_once_ceiling_exceeded() -> None:
    guard = CostGuard(max_cost_usd_per_review=1.0)
    review_id = uuid4()

    guard.record_and_check(review_id, 0.4)
    guard.record_and_check(review_id, 0.4)  # 0.8 total, still under budget

    with pytest.raises(CostBudgetExceededError):
        guard.record_and_check(review_id, 0.3)  # 1.1 total, over budget


def test_record_and_check_tracks_reviews_independently() -> None:
    guard = CostGuard(max_cost_usd_per_review=1.0)
    review_a, review_b = uuid4(), uuid4()

    guard.record_and_check(review_a, 0.9)
    # review_b's spend is unaffected by review_a's — no cross-review leak.
    guard.record_and_check(review_b, 0.9)


class _FakeInnerLLMClient(LLMClientPort):
    def __init__(self, cost_usd: float) -> None:
        self._cost_usd = cost_usd

    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        return LLMResponse(
            content="ok",
            model="fake",
            input_tokens=1,
            output_tokens=1,
            cost_usd=self._cost_usd,
        )


class _FakeCallLog:
    def __init__(self) -> None:
        self.recorded: list[dict[str, object]] = []

    async def record(self, **kwargs: object) -> None:
        self.recorded.append(kwargs)

    async def sum_usage_for_review(self, review_id: UUID) -> tuple[int, int, float]:
        raise NotImplementedError


class _FakeCostGuard:
    def __init__(self) -> None:
        self.calls: list[tuple[UUID, float]] = []

    def record_and_check(self, review_id: UUID, cost_usd: float) -> None:
        self.calls.append((review_id, cost_usd))


async def test_logging_llm_client_calls_cost_guard_after_every_completion() -> None:
    review_id = uuid4()
    cost_guard = _FakeCostGuard()
    call_log = _FakeCallLog()
    client = LoggingLLMClient(
        _FakeInnerLLMClient(cost_usd=0.05),
        call_log,
        cost_guard,
        review_id=review_id,
        task_type="pr_review",
    )

    await client.complete(system="sys", messages=[{"role": "user", "content": "hi"}])
    await client.complete(system="sys", messages=[{"role": "user", "content": "hi"}])

    assert cost_guard.calls == [(review_id, 0.05), (review_id, 0.05)]
    assert len(call_log.recorded) == 2  # logging always happens, regardless of budget


async def test_logging_llm_client_logs_before_the_budget_check_can_abort() -> None:
    """A call that pushes the review over budget must still be logged for
    cost-accounting purposes (SPEC OBS-05/COST-02/LLM-07) before
    `CostBudgetExceededError` propagates."""
    review_id = uuid4()
    real_guard = CostGuard(max_cost_usd_per_review=0.01)
    call_log = _FakeCallLog()
    client = LoggingLLMClient(
        _FakeInnerLLMClient(cost_usd=1.0),
        call_log,
        real_guard,
        review_id=review_id,
        task_type="pr_review",
    )

    with pytest.raises(CostBudgetExceededError):
        await client.complete(
            system="sys", messages=[{"role": "user", "content": "hi"}]
        )

    assert len(call_log.recorded) == 1
