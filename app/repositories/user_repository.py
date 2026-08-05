from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.user import User
from app.core.entities.user_repository_role import Role, role_satisfies
from app.core.ports.access_control import UserRepositoryPort
from app.models.orm.user import UserORM
from app.models.orm.user_repository_role import UserRepositoryRoleORM


def _to_entity(row: UserORM) -> User:
    return User(
        id=row.id,
        email=row.email,
        display_name=row.display_name,
        created_at=row.created_at,
        sso_subject=row.sso_subject,
        is_platform_admin=row.is_platform_admin,
    )


class SqlAlchemyUserRepository(UserRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_or_create_by_sso_subject(
        self, *, sso_subject: str, email: str, display_name: str
    ) -> User:
        result = await self._session.execute(
            select(UserORM).where(UserORM.sso_subject == sso_subject)
        )
        row = result.scalar_one_or_none()
        if row is not None:
            return _to_entity(row)

        row = UserORM(sso_subject=sso_subject, email=email, display_name=display_name)
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_entity(row)

    async def user_has_role(
        self, user_id: UUID, repository_id: UUID, role: Role
    ) -> bool:
        # `user_repository_role` is FORCE ROW LEVEL SECURITY'd (Epic P3
        # migration 4f2770575a58), and this method's caller (`require_role`,
        # via the plain `get_session`-backed `get_user_repository`) has no
        # reason to have already set the tenant GUC — a route gated by
        # `require_role` may be the very first tenant-scoped query in its
        # request. Setting it here, from the `repository_id` this method
        # already has, makes the check self-sufficient regardless of the
        # session's prior state (found by tracing what a real, non-superuser
        # `app_dsn` connection actually does here — not caught by the
        # existing unit test, which exercises `require_role` against a
        # `FakeUserRepository`, or the existing integration test, which
        # queries via the superuser `dsn` connection that bypasses RLS
        # regardless of FORCE).
        await self._session.execute(
            text("SELECT set_config('app.current_repository_id', :rid, true)"),
            {"rid": str(repository_id)},
        )
        result = await self._session.execute(
            select(UserRepositoryRoleORM.role).where(
                UserRepositoryRoleORM.user_id == user_id,
                UserRepositoryRoleORM.repository_id == repository_id,
            )
        )
        actual_role = result.scalar_one_or_none()
        if actual_role is None:
            return False
        return role_satisfies(Role(actual_role), role)

    async def user_is_platform_admin(self, user_id: UUID) -> bool:
        result = await self._session.execute(
            select(UserORM.is_platform_admin).where(UserORM.id == user_id)
        )
        return bool(result.scalar_one_or_none())
