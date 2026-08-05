from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ports.llm_call_log import LLMCallLogPort
from app.models.orm.llm_call_log import LLMCallLogORM


class SqlAlchemyLLMCallLog(LLMCallLogPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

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
    ) -> None:
        self._session.add(
            LLMCallLogORM(
                review_id=review_id,
                task_type=task_type,
                model_id=model_id,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost_usd,
                latency_ms=latency_ms,
                used_fallback=used_fallback,
            )
        )
        await self._session.commit()

    async def sum_usage_for_review(self, review_id: UUID) -> tuple[int, int, float]:
        result = await self._session.execute(
            select(
                func.coalesce(func.sum(LLMCallLogORM.input_tokens), 0),
                func.coalesce(func.sum(LLMCallLogORM.output_tokens), 0),
                func.coalesce(func.sum(LLMCallLogORM.cost_usd), 0),
            ).where(LLMCallLogORM.review_id == review_id)
        )
        input_tokens, output_tokens, cost_usd = result.one()
        return int(input_tokens), int(output_tokens), float(cost_usd)
