import time
from uuid import UUID

from app.core.ports.cost_guard import CostGuardPort
from app.core.ports.llm_call_log import LLMCallLogPort
from app.core.ports.llm_client import LLMClientPort, LLMResponse


class LoggingLLMClient(LLMClientPort):
    """Decorator over any `LLMClientPort` — durably logs every call's
    cost/tokens/latency to `llm_call_log` (SPEC §16.3) without widening
    the port's own signature, and checks cumulative spend against the
    review's cost ceiling immediately after (SPEC §11.3 Cost Guard,
    Plan `CRA-P5-08`) — the one place a per-call `cost_usd` is already
    known, since the orchestrator itself has no visibility into
    per-LLM-call cost. One instance is constructed per review/task at the
    composition root, wrapping the shared client singleton, so
    `review_id`/`task_type` don't need to travel through every call site."""

    def __init__(
        self,
        inner: LLMClientPort,
        call_log: LLMCallLogPort,
        cost_guard: CostGuardPort,
        *,
        review_id: UUID,
        task_type: str,
    ) -> None:
        self._inner = inner
        self._call_log = call_log
        self._cost_guard = cost_guard
        self._review_id = review_id
        self._task_type = task_type

    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        start = time.monotonic()
        response = await self._inner.complete(system=system, messages=messages)
        latency_ms = int((time.monotonic() - start) * 1000)

        await self._call_log.record(
            review_id=self._review_id,
            task_type=self._task_type,
            model_id=response.model,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            cost_usd=response.cost_usd,
            latency_ms=latency_ms,
            used_fallback=response.used_fallback,
        )
        # Logging happens unconditionally above (every call is recorded
        # regardless of budget outcome, SPEC OBS-05/COST-02/LLM-07); the
        # budget check happens last so a call that pushes the review over
        # budget is still logged for cost-accounting purposes before the
        # error aborts the review.
        self._cost_guard.record_and_check(self._review_id, response.cost_usd)
        return response
