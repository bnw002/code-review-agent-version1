from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.rule_acceptance_stat import RuleAcceptanceStat
from app.core.ports.rule_acceptance_repository import RuleAcceptanceRepositoryPort
from app.models.orm.rule_acceptance_stat import RuleAcceptanceStatORM


def _to_entity(row: RuleAcceptanceStatORM) -> RuleAcceptanceStat:
    return RuleAcceptanceStat(
        id=row.id,
        repository_id=row.repository_id,
        rule_id=row.rule_id,
        accepted_count=row.accepted_count,
        rejected_count=row.rejected_count,
        updated_at=row.updated_at,
    )


class SqlAlchemyRuleAcceptanceRepository(RuleAcceptanceRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _get_row(
        self, repository_id: UUID, rule_id: str
    ) -> RuleAcceptanceStatORM | None:
        result = await self._session.execute(
            select(RuleAcceptanceStatORM).where(
                RuleAcceptanceStatORM.repository_id == repository_id,
                RuleAcceptanceStatORM.rule_id == rule_id,
            )
        )
        return result.scalars().first()

    async def get_rate(self, repository_id: UUID, rule_id: str) -> float | None:
        row = await self._get_row(repository_id, rule_id)
        if row is None:
            return None
        return _to_entity(row).acceptance_rate

    async def record_counts(
        self,
        repository_id: UUID,
        rule_id: str,
        *,
        accepted_count: int,
        rejected_count: int,
    ) -> RuleAcceptanceStat:
        row = await self._get_row(repository_id, rule_id)
        if row is None:
            row = RuleAcceptanceStatORM(repository_id=repository_id, rule_id=rule_id)
            self._session.add(row)
        row.accepted_count = accepted_count
        row.rejected_count = rejected_count
        await self._session.commit()
        await self._session.refresh(row)
        return _to_entity(row)
