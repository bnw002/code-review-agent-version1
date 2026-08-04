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
