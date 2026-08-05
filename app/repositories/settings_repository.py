from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ports.settings_repository import SettingsRepositoryPort
from app.models.orm.feature_flag_override import FeatureFlagOverrideORM

_GLOBAL_SETTINGS_KEY = "global_settings"


class SqlAlchemySettingsRepository(SettingsRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _get_row(self) -> FeatureFlagOverrideORM | None:
        result = await self._session.execute(
            select(FeatureFlagOverrideORM).where(
                FeatureFlagOverrideORM.repository_id.is_(None),
                FeatureFlagOverrideORM.flag_key == _GLOBAL_SETTINGS_KEY,
            )
        )
        return result.scalars().first()

    async def get_global(self) -> dict[str, Any]:
        row = await self._get_row()
        return {} if row is None else dict(row.value)

    async def set_global(self, values: dict[str, Any]) -> dict[str, Any]:
        row = await self._get_row()
        if row is None:
            row = FeatureFlagOverrideORM(
                repository_id=None, flag_key=_GLOBAL_SETTINGS_KEY, value=values
            )
            self._session.add(row)
        else:
            row.value = {**row.value, **values}
        await self._session.commit()
        await self._session.refresh(row)
        return dict(row.value)
