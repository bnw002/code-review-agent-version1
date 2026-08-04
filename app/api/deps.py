from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import Depends, Header, Path
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config.settings import get_settings
from app.core.entities.user import User
from app.core.exceptions import MissingTenantScopeError, UnauthorizedError
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort
from app.security.auth import JWTValidator

# Module-level lazy singletons. `app/api` sits at the top of the layered
# import-linter contract (Scaffold §8.2), so it — unlike app/repositories,
# app/tools, etc. — is allowed to import app.config directly; this is the
# one place the DSN/JWKS config actually gets read.
_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None
_jwt_validator: JWTValidator | None = None


def _get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _engine, _sessionmaker
    if _sessionmaker is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.database.dsn,
            pool_size=settings.database.pool_size,
            max_overflow=settings.database.pool_max_overflow,
        )
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _sessionmaker


def _get_jwt_validator() -> JWTValidator:
    global _jwt_validator
    if _jwt_validator is None:
        settings = get_settings()
        _jwt_validator = JWTValidator(
            jwks_url=settings.security.jwks_url, audience=settings.security.audience
        )
    return _jwt_validator


async def get_session() -> AsyncIterator[AsyncSession]:
    sessionmaker = _get_sessionmaker()
    async with sessionmaker() as session:
        yield session


async def get_tenant_scoped_session(
    repository_id: UUID = Path(...),
) -> AsyncIterator[AsyncSession]:
    """Every memory/finding/review query mandatory-passes `repository_id`
    (SPEC §10.4) — sets the session-local GUC RLS policies key off, inside
    the same transaction, so it can never leak across a pooled connection."""
    if repository_id is None:
        raise MissingTenantScopeError(
            "repository_id is required for tenant-scoped access"
        )
    sessionmaker = _get_sessionmaker()
    async with sessionmaker() as session:
        await session.execute(
            text("SELECT set_config('app.current_repository_id', :rid, true)"),
            {"rid": str(repository_id)},
        )
        yield session


async def get_user_repository(
    session: AsyncSession = Depends(get_session),
) -> UserRepositoryPort:
    """Abstract dependency, overridden by the composition root
    (`app/main.py`) with the concrete SQLAlchemy implementation.
    `app.api` must never import `app.repositories`/`app.models.orm`
    itself — even transitively — per the "api must not import ORM models
    directly" import-linter contract (SPEC §12.7); a direct
    `SqlAlchemyUserRepository(session)` construction here was tried and
    caught by that exact contract during Epic P2 development."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_audit_log(
    session: AsyncSession = Depends(get_session),
) -> AuditLogPort:
    """Abstract dependency — see `get_user_repository` above for why this
    can't construct `SqlAlchemyAuditLog` directly here."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_current_user(
    authorization: str = Header(default=""),
    user_repository: UserRepositoryPort = Depends(get_user_repository),
) -> User:
    if not authorization.startswith("Bearer "):
        raise UnauthorizedError("missing or malformed Authorization header")
    token = authorization.removeprefix("Bearer ")
    claims = _get_jwt_validator().validate(token)

    # Identity is proven by the JWT signature; authorization (is_platform_admin,
    # per-repository roles) is always looked up from our own database, never
    # trusted from token claims (SPEC §19.3).
    return await user_repository.get_or_create_by_sso_subject(
        sso_subject=str(claims["sub"]),
        email=str(claims.get("email", "")),
        display_name=str(claims.get("name", claims.get("email", ""))),
    )
