from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.repository import Repository
from app.core.ports.repository_repository import RepositoryRepositoryPort
from app.models.orm.repository import RepositoryORM


def _to_entity(row: RepositoryORM) -> Repository:
    return Repository(
        id=row.id,
        owner=row.owner,
        name=row.name,
        default_branch=row.default_branch,
        installation_id=row.installation_id,
        created_at=row.created_at,
        languages=tuple(row.languages),
        status=row.status,
    )


class SqlAlchemyRepositoryRepository(RepositoryRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, repository: Repository) -> Repository:
        row = RepositoryORM(
            owner=repository.owner,
            name=repository.name,
            default_branch=repository.default_branch,
            installation_id=repository.installation_id,
            languages=list(repository.languages),
            status=repository.status,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_entity(row)

    async def get(self, repository_id: UUID) -> Repository | None:
        row = await self._session.get(RepositoryORM, repository_id)
        return _to_entity(row) if row is not None else None

    async def get_by_owner_and_name(self, owner: str, name: str) -> Repository | None:
        result = await self._session.execute(
            select(RepositoryORM).where(
                RepositoryORM.owner == owner, RepositoryORM.name == name
            )
        )
        row = result.scalars().first()
        return _to_entity(row) if row is not None else None

    async def list_all(self, *, search: str | None = None) -> list[Repository]:
        stmt = select(RepositoryORM)
        if search:
            stmt = stmt.where(RepositoryORM.name.ilike(f"%{search}%"))
        result = await self._session.execute(stmt.order_by(RepositoryORM.name))
        return [_to_entity(row) for row in result.scalars()]
