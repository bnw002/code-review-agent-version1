from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.user_repository_role import Role
from app.models.orm.repository import RepositoryORM
from app.models.orm.user_repository_role import UserRepositoryRoleORM
from app.repositories.audit_log_repository import SqlAlchemyAuditLog
from app.repositories.user_repository import SqlAlchemyUserRepository


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    """Runs against the already-migrated Compose Postgres (docker compose
    up postgres) — a real-DB integration test, per TEST-02 ("every
    Protocol port has at least one contract test against its real
    implementation, not just its Fake*")."""
    engine = create_async_engine(get_settings().database.dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with sessionmaker() as session:
        yield session
    await engine.dispose()


async def test_get_or_create_by_sso_subject_persists_and_is_idempotent(
    session: AsyncSession,
) -> None:
    repo = SqlAlchemyUserRepository(session)
    unique = uuid4()
    sso_subject = f"sub-{unique}"
    email = f"dev-{unique}@example.com"

    first = await repo.get_or_create_by_sso_subject(
        sso_subject=sso_subject, email=email, display_name="Dev"
    )
    second = await repo.get_or_create_by_sso_subject(
        sso_subject=sso_subject, email=email, display_name="Dev"
    )

    assert first.id == second.id
    assert first.is_platform_admin is False


async def test_user_has_role_reflects_granted_role_and_nothing_else(
    session: AsyncSession,
) -> None:
    user_repo = SqlAlchemyUserRepository(session)
    unique = uuid4()
    user = await user_repo.get_or_create_by_sso_subject(
        sso_subject=f"sub-{unique}",
        email=f"dev2-{unique}@example.com",
        display_name="Dev2",
    )
    repository = RepositoryORM(
        owner="acme",
        name=f"widgets-{uuid4()}",
        default_branch="main",
        installation_id="inst-1",
    )
    session.add(repository)
    await session.flush()

    session.add(
        UserRepositoryRoleORM(
            user_id=user.id, repository_id=repository.id, role=Role.REVIEWER
        )
    )
    await session.commit()

    assert await user_repo.user_has_role(user.id, repository.id, Role.VIEWER) is True
    assert await user_repo.user_has_role(user.id, repository.id, Role.REVIEWER) is True
    assert await user_repo.user_has_role(user.id, repository.id, Role.ADMIN) is False
    assert await user_repo.user_has_role(uuid4(), repository.id, Role.VIEWER) is False


async def test_user_has_role_works_via_app_dsn_with_no_prior_guc(
    session: AsyncSession,
) -> None:
    """Regression test for a real bug found during Epic P5 development:
    `user_repository_role` is FORCE ROW LEVEL SECURITY'd, and
    `user_has_role` is the method every `require_role`-gated route calls
    for its RBAC check — but nothing upstream of it (`get_user_repository`
    uses the plain, non-tenant-scoped `get_session`) ever set the tenant
    GUC. Confirmed directly: querying any FORCE-RLS'd table via the real
    `cra_app` connection with no prior `set_config` call raised
    `unrecognized configuration parameter` outright. `user_has_role` now
    sets the GUC itself from its own `repository_id` parameter, so it
    must succeed here even though this fixture's session (unlike the
    other tests in this file, which use the admin `.dsn` role that
    bypasses RLS unconditionally) is opened fresh, via the real
    restricted `app_dsn` role, with no GUC ever set on it."""
    admin_repo = SqlAlchemyUserRepository(session)
    unique = uuid4()
    user = await admin_repo.get_or_create_by_sso_subject(
        sso_subject=f"sub-{unique}",
        email=f"dev3-{unique}@example.com",
        display_name="Dev3",
    )
    repository = RepositoryORM(
        owner="acme",
        name=f"widgets-{uuid4()}",
        default_branch="main",
        installation_id="inst-1",
    )
    session.add(repository)
    await session.flush()
    session.add(
        UserRepositoryRoleORM(
            user_id=user.id, repository_id=repository.id, role=Role.ADMIN
        )
    )
    await session.commit()

    engine = create_async_engine(get_settings().database.app_dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessionmaker() as app_session:
            app_repo = SqlAlchemyUserRepository(app_session)
            assert (
                await app_repo.user_has_role(user.id, repository.id, Role.ADMIN) is True
            )
            assert await app_repo.user_has_role(user.id, uuid4(), Role.VIEWER) is False
    finally:
        await engine.dispose()


async def test_audit_log_record_persists_a_row(session: AsyncSession) -> None:
    user_repo = SqlAlchemyUserRepository(session)
    unique = uuid4()
    actor = await user_repo.get_or_create_by_sso_subject(
        sso_subject=f"sub-{unique}",
        email=f"auditor-{unique}@example.com",
        display_name="Auditor",
    )
    audit_log = SqlAlchemyAuditLog(session)

    # Succeeds against the real schema/FK constraints (actor_id references
    # a real `user` row) — the insert + commit not raising is the assertion.
    await audit_log.record(
        actor_id=actor.id,
        event_type="rbac_denied",
        repository_id=None,
        payload={"required_role": "admin"},
    )
