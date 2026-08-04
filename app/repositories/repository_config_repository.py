from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.repository_config import RepositoryConfig
from app.core.ports.repository_config_repository import RepositoryConfigRepositoryPort
from app.models.orm.repository_config import RepositoryConfigORM


def _to_entity(row: RepositoryConfigORM) -> RepositoryConfig:
    return RepositoryConfig(
        id=row.id,
        repository_id=row.repository_id,
        version=row.version,
        updated_at=row.updated_at,
        enabled_engines=tuple(row.enabled_engines),
        confidence_thresholds=dict(row.confidence_thresholds),
        suppressed_rule_ids=tuple(row.suppressions),
        custom_rules=dict(row.custom_rules),
    )


class SqlAlchemyRepositoryConfigRepository(RepositoryConfigRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, repository_id: UUID) -> RepositoryConfig | None:
        result = await self._session.execute(
            select(RepositoryConfigORM)
            .where(RepositoryConfigORM.repository_id == repository_id)
            .order_by(RepositoryConfigORM.version.desc())
        )
        row = result.scalars().first()
        return _to_entity(row) if row is not None else None

    async def _get_or_create_row(self, repository_id: UUID) -> RepositoryConfigORM:
        result = await self._session.execute(
            select(RepositoryConfigORM)
            .where(RepositoryConfigORM.repository_id == repository_id)
            .order_by(RepositoryConfigORM.version.desc())
        )
        row = result.scalars().first()
        if row is None:
            row = RepositoryConfigORM(repository_id=repository_id, version=1)
            self._session.add(row)
        return row

    async def set_suppressions(
        self, repository_id: UUID, suppressed_rule_ids: list[str]
    ) -> RepositoryConfig:
        row = await self._get_or_create_row(repository_id)
        row.suppressions = suppressed_rule_ids
        await self._session.commit()
        await self._session.refresh(row)
        return _to_entity(row)

    async def set_custom_rules(
        self, repository_id: UUID, custom_rules: dict[str, Any]
    ) -> RepositoryConfig:
        row = await self._get_or_create_row(repository_id)
        row.custom_rules = custom_rules
        await self._session.commit()
        await self._session.refresh(row)
        return _to_entity(row)

    async def set_enabled_engines(
        self, repository_id: UUID, enabled_engines: list[str]
    ) -> RepositoryConfig:
        row = await self._get_or_create_row(repository_id)
        row.enabled_engines = enabled_engines
        await self._session.commit()
        await self._session.refresh(row)
        return _to_entity(row)

    async def set_confidence_thresholds(
        self, repository_id: UUID, confidence_thresholds: dict[str, float]
    ) -> RepositoryConfig:
        row = await self._get_or_create_row(repository_id)
        row.confidence_thresholds = confidence_thresholds
        await self._session.commit()
        await self._session.refresh(row)
        return _to_entity(row)
