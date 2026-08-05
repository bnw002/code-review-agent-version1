from typing import Protocol
from uuid import UUID


class LLMCallLogPort(Protocol):
    async def record(
        self,
        *,
        review_id: UUID,
        task_type: str,
        model_id: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        latency_ms: int,
        used_fallback: bool,
    ) -> None: ...

    async def sum_usage_for_review(self, review_id: UUID) -> tuple[int, int, float]:
        """`(input_tokens, output_tokens, cost_usd)` totals across every
        logged call for this review — backs `GET /reviews/{id}/report`'s
        `usage` field (SPEC §15.4)."""
        ...
