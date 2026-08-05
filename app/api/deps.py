from collections.abc import AsyncIterator
from pathlib import Path as FilePath
from uuid import UUID

from fastapi import Depends, Header, Path
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.agents.report import ReportGenerator
from app.config.settings import get_settings
from app.core.entities.user import User
from app.core.exceptions import (
    MissingTenantScopeError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.events import EventPublisherPort
from app.core.ports.feedback_repository import FeedbackRepositoryPort
from app.core.ports.finding_repository import FindingRepositoryPort
from app.core.ports.github_integration import GitHubIntegrationPort
from app.core.ports.llm_call_log import LLMCallLogPort
from app.core.ports.repository_config_repository import RepositoryConfigRepositoryPort
from app.core.ports.repository_repository import RepositoryRepositoryPort
from app.core.ports.review_repository import ReviewRepositoryPort
from app.core.ports.review_task_repository import ReviewTaskRepositoryPort
from app.core.ports.settings_repository import SettingsRepositoryPort
from app.core.ports.stats_service import StatsServicePort
from app.core.ports.task_queue import TaskQueuePort
from app.prompts.manager import PromptManager
from app.security.auth import JWTValidator

_PROMPT_LIBRARY_DIR = FilePath(__file__).parent.parent / "prompts" / "library"

# Module-level lazy singletons. `app/api` sits at the top of the layered
# import-linter contract (Scaffold §8.2), so it — unlike app/repositories,
# app/tools, etc. — is allowed to import app.config directly; this is the
# one place the DSN/JWKS config actually gets read.
_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None
_admin_engine: AsyncEngine | None = None
_admin_sessionmaker: async_sessionmaker[AsyncSession] | None = None
_jwt_validator: JWTValidator | None = None
_report_generator: ReportGenerator | None = None


def _get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _engine, _sessionmaker
    if _sessionmaker is None:
        settings = get_settings()
        # app_dsn, not dsn: the app's own queries must run as the
        # restricted, non-superuser role for RLS to apply at all (SPEC
        # §16.9) — dsn is the migration/admin superuser identity.
        _engine = create_async_engine(
            settings.database.app_dsn,
            pool_size=settings.database.pool_size,
            max_overflow=settings.database.pool_max_overflow,
        )
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _sessionmaker


def _get_admin_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """The migration/admin identity — used ONLY for
    `resolve_repository_id_for_finding` below, a narrow "which tenant
    does this opaque ID belong to" lookup that must run before any
    tenant scope can even be established (RLS's GUC-based policies have
    no way to answer that question about themselves). Every other query
    in the app uses `_get_sessionmaker()`'s restricted `app_dsn` role."""
    global _admin_engine, _admin_sessionmaker
    if _admin_sessionmaker is None:
        settings = get_settings()
        _admin_engine = create_async_engine(settings.database.dsn)
        _admin_sessionmaker = async_sessionmaker(_admin_engine, expire_on_commit=False)
    return _admin_sessionmaker


def _get_jwt_validator() -> JWTValidator:
    global _jwt_validator
    if _jwt_validator is None:
        settings = get_settings()
        _jwt_validator = JWTValidator(
            jwks_url=settings.security.jwks_url, audience=settings.security.audience
        )
    return _jwt_validator


def get_jwt_validator() -> JWTValidator:
    """Public wrapper — `app/api/ws/reviews.py` needs to validate the
    `?token=` query param manually (a WebSocket handshake has no
    `Authorization` header to route through `get_current_user`)."""
    return _get_jwt_validator()


def get_report_generator() -> ReportGenerator:
    """No `llm_client` — `GET /reviews/{id}/report` regenerates the
    report on read from persisted findings, deterministically; the
    LLM-generated executive-summary paragraph is best-effort at review
    time only (posted to GitHub), not worth a fresh LLM call on every
    dashboard page view."""
    global _report_generator
    if _report_generator is None:
        _report_generator = ReportGenerator(PromptManager(_PROMPT_LIBRARY_DIR))
    return _report_generator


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


async def resolve_repository_id_for_finding(finding_id: UUID) -> UUID:
    """`POST /findings/{finding_id}/feedback` has no `repository_id` in
    its path at all (SPEC §15.4's literal route shape), so — unlike
    `get_tenant_scoped_session` above, which reads `repository_id`
    straight from the path — this must first discover which repository
    owns `finding_id`. That lookup is exactly the kind of query RLS
    itself can't answer (its policies require the tenant scope to
    already be set), so it runs once via the admin identity; every
    subsequent operation for this request (the RBAC check, the feedback
    write) uses the properly tenant-scoped connection this resolves for
    via `get_finding_tenant_scoped_session` below."""
    sessionmaker = _get_admin_sessionmaker()
    async with sessionmaker() as session:
        result = await session.execute(
            text(
                "SELECT r.repository_id FROM finding f "
                "JOIN review r ON f.review_id = r.id WHERE f.id = :finding_id"
            ),
            {"finding_id": str(finding_id)},
        )
        row = result.first()
        if row is None:
            raise NotFoundError(f"finding {finding_id} not found")
        return UUID(str(row[0]))


async def get_finding_tenant_scoped_session(
    repository_id: UUID = Depends(resolve_repository_id_for_finding),
) -> AsyncIterator[AsyncSession]:
    sessionmaker = _get_sessionmaker()
    async with sessionmaker() as session:
        await session.execute(
            text("SELECT set_config('app.current_repository_id', :rid, true)"),
            {"rid": str(repository_id)},
        )
        yield session


async def get_feedback_repository(
    session: AsyncSession = Depends(get_finding_tenant_scoped_session),
) -> FeedbackRepositoryPort:
    """Abstract dependency — see `get_user_repository` for why this can't
    construct `SqlAlchemyFeedbackRepository` directly here."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def resolve_repository_id_for_review(review_id: UUID) -> UUID:
    """Same "resolve the tenant before RLS can apply" bootstrap as
    `resolve_repository_id_for_finding` above — `GET /reviews/{id}`,
    `.../findings`, and `.../report` all take only an opaque `review_id`
    (SPEC §15.4's literal route shapes), with no `repository_id` in the
    path to scope from directly."""
    sessionmaker = _get_admin_sessionmaker()
    async with sessionmaker() as session:
        result = await session.execute(
            text("SELECT repository_id FROM review WHERE id = :review_id"),
            {"review_id": str(review_id)},
        )
        row = result.first()
        if row is None:
            raise NotFoundError(f"review {review_id} not found")
        return UUID(str(row[0]))


async def get_review_tenant_scoped_session(
    repository_id: UUID = Depends(resolve_repository_id_for_review),
) -> AsyncIterator[AsyncSession]:
    sessionmaker = _get_sessionmaker()
    async with sessionmaker() as session:
        await session.execute(
            text("SELECT set_config('app.current_repository_id', :rid, true)"),
            {"rid": str(repository_id)},
        )
        yield session


async def get_review_repository_scoped(
    session: AsyncSession = Depends(get_review_tenant_scoped_session),
) -> ReviewRepositoryPort:
    """Distinct from `get_review_repository` below: that one backs
    routes where `repository_id` is already known upfront (the webhook
    handler, `POST /reviews`'s request body) and relies on
    `SqlAlchemyReviewRepository`'s own repository_id-bearing methods to
    self-scope; this one backs the opaque-`review_id`-only routes
    (`.get()`/`.update_status()` have no `repository_id` parameter of
    their own to self-scope from)."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_finding_repository_scoped(
    session: AsyncSession = Depends(get_review_tenant_scoped_session),
) -> FindingRepositoryPort:
    """Abstract dependency — see `get_review_repository_scoped` above."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_review_task_repository_scoped(
    session: AsyncSession = Depends(get_review_tenant_scoped_session),
) -> ReviewTaskRepositoryPort:
    """Abstract dependency — backs `GET /reviews/{id}`'s `progress` field
    (SPEC §15.4), read from the `review_task` rows the orchestrator now
    writes per-engine (see `app/agents/orchestrator.py`)."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_llm_call_log_scoped(
    session: AsyncSession = Depends(get_review_tenant_scoped_session),
) -> LLMCallLogPort:
    """Abstract dependency — backs `GET /reviews/{id}/report`'s `usage`
    totals (SPEC §15.4)."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_settings_repository(
    session: AsyncSession = Depends(get_session),
) -> SettingsRepositoryPort:
    """Plain (non-tenant-scoped) session — global settings are stored as
    a `repository_id IS NULL` row, which every RLS policy now admits
    unconditionally regardless of the GUC (migration f938d4558e22), so no
    tenant scope is needed — or answerable, since these rows aren't
    tenant data at all."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_stats_service(
    session: AsyncSession = Depends(get_tenant_scoped_session),
) -> StatsServicePort:
    """Abstract dependency — this is deliberately here rather than
    `app/api/v1/repositories.py` importing `app.services.stats_service`
    directly: `StatsService` imports ORM models directly (it's in the
    `services` tier, where that's allowed), and `app.api` importing it
    would transitively reach `app.models.orm` through `app.services`,
    tripping the "api must not import ORM models directly" contract
    (SPEC §12.7) even though no direct import exists — the same
    transitive-violation shape Epic P2 already found and fixed once for
    `app.api.deps` reaching `app.models.orm` through `app.repositories`."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_event_publisher() -> EventPublisherPort:
    """Abstract dependency — the concrete `RedisEventPublisher` wraps the
    same long-lived Redis client the arq pool needs, constructed once at
    process startup in `app/main.py`'s lifespan, not per-request."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_repository_config_repository(
    session: AsyncSession = Depends(get_tenant_scoped_session),
) -> RepositoryConfigRepositoryPort:
    """Abstract dependency — see `get_user_repository` for why this can't
    construct `SqlAlchemyRepositoryConfigRepository` directly here."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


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


async def get_repository_repository(
    session: AsyncSession = Depends(get_session),
) -> RepositoryRepositoryPort:
    """Abstract dependency — see `get_user_repository` for why this can't
    construct `SqlAlchemyRepositoryRepository` directly here."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_review_repository(
    session: AsyncSession = Depends(get_session),
) -> ReviewRepositoryPort:
    """Abstract dependency — see `get_user_repository` for why this can't
    construct `SqlAlchemyReviewRepository` directly here."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_finding_repository(
    session: AsyncSession = Depends(get_session),
) -> FindingRepositoryPort:
    """Plain (non-review-scoped) variant for `GET /reviews`'s per-item
    findings-count lookup — deliberately shares its session with
    `get_review_repository` above (both depend on the same
    `Depends(get_session)`, which FastAPI resolves once per request), so
    the GUC `ReviewRepositoryPort.list_filtered`'s self-scoping sets
    remains valid for this query too, within the same transaction. Not
    the same dependency as `get_finding_repository_scoped`, which needs a
    `review_id` path parameter this route doesn't have."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


async def get_task_queue() -> TaskQueuePort:
    """Abstract dependency — the concrete arq-backed pool is constructed
    once at process startup (app/main.py's lifespan) and can't live here
    since `arq`'s connection needs the app lifecycle, not a per-request
    scope."""
    raise NotImplementedError("overridden by the composition root (app/main.py)")


def get_webhook_secret() -> str:
    return get_settings().github.webhook_secret.get_secret_value()


async def get_github_integration() -> GitHubIntegrationPort:
    """Abstract dependency — the concrete `GitHubIntegration` (MCP-primary,
    REST-fallback) is wired once at process startup in `app/main.py`,
    since both its collaborators (`MCPGateway`, `GithubRestClient`) hold
    long-lived HTTP clients, not per-request state."""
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
