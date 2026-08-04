import time
from uuid import UUID

from app.core.ports.llm_call_log import LLMCallLogPort
from app.core.ports.llm_client import LLMClientPort, LLMResponse


class LoggingLLMClient(LLMClientPort):
    """Decorator over any `LLMClientPort` — durably logs every call's
    cost/tokens/latency to `llm_call_log` (SPEC §16.3) without widening
    the port's own signature. One instance is constructed per review/task
    at the composition root, wrapping the shared client singleton, so
    `review_id`/`task_type` don't need to travel through every call site."""

    def __init__(
        self,
        inner: LLMClientPort,
        call_log: LLMCallLogPort,
        *,
        review_id: UUID,
        task_type: str,
    ) -> None:
        self._inner = inner
        self._call_log = call_log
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
        return response
