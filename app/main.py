from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis.asyncio as redis
from arq import ArqRedis, create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import make_asgi_app
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api import deps
from app.api.v1 import findings as findings_router
from app.api.v1 import repositories as repositories_router
from app.api.v1 import repository_config as repository_config_router
from app.api.v1 import reviews as reviews_router
from app.api.v1 import settings as settings_router
from app.api.webhooks import github as github_webhook_router
from app.api.ws import reviews as reviews_ws_router
from app.config.settings import get_settings
from app.core.exceptions import CRAError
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
from app.observability import setup_observability
from app.repositories.audit_log_repository import SqlAlchemyAuditLog
from app.repositories.feedback_repository import SqlAlchemyFeedbackRepository
from app.repositories.finding_repository import SqlAlchemyFindingRepository
from app.repositories.llm_call_log_repository import SqlAlchemyLLMCallLog
from app.repositories.repository_config_repository import (
    SqlAlchemyRepositoryConfigRepository,
)
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository
from app.repositories.review_task_repository import SqlAlchemyReviewTaskRepository
from app.repositories.settings_repository import SqlAlchemySettingsRepository
from app.repositories.user_repository import SqlAlchemyUserRepository
from app.services.stats_service import StatsService
from app.tools.events.redis_publisher import RedisEventPublisher
from app.tools.github.fake_integration import FakeGitHubIntegration
from app.tools.github.integration import GitHubIntegration
from app.tools.github.rest_client import GithubRestClient
from app.tools.mcp.gateway import MCPGateway
from app.tools.queue.arq_queue import ArqTaskQueue

_arq_pool: ArqRedis | None = None
_github_integration: GitHubIntegrationPort | None = None
_redis_client: redis.Redis | None = None
_event_publisher: EventPublisherPort | None = None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    global _arq_pool, _github_integration, _redis_client, _event_publisher
    settings = get_settings()  # fail-fast on invalid config (SPEC §14.4)
    _arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis.dsn))
    if settings.github.use_fake_integration:
        # See GithubSettings.use_fake_integration's own comment — manual
        # local testing only, never touches MCP or real GitHub.
        _github_integration = FakeGitHubIntegration()
    else:
        mcp = MCPGateway(
            server_url=settings.mcp.server_url, timeout_s=settings.mcp.timeout_s
        )
        rest_fallback = GithubRestClient(
            base_url=settings.github.api_base_url,
            app_id=settings.github.app_id,
            private_key=settings.github.private_key.get_secret_value(),
        )
        _github_integration = GitHubIntegration(mcp, rest_fallback)
    _redis_client = redis.Redis.from_url(settings.redis.dsn)
    _event_publisher = RedisEventPublisher(_redis_client)
    yield
    if _arq_pool is not None:
        await _arq_pool.aclose()
    if _redis_client is not None:
        await _redis_client.aclose()


# CRA-P8-04 (SPEC §21.8): instrument once, centrally, before the app
# object exists — same "fail fast on invalid config" moment `get_settings()`
# already represents elsewhere in this file.
setup_observability(
    service_name="cra-api",
    logging_settings=get_settings().logging,
    metrics_port=None,  # mounted as an ASGI sub-app below instead
)

app = FastAPI(title="Code Review Agent", lifespan=lifespan)
app.include_router(repositories_router.router, prefix="/api/v1")
app.include_router(repository_config_router.router, prefix="/api/v1")
app.include_router(findings_router.router, prefix="/api/v1")
app.include_router(reviews_router.router, prefix="/api/v1")
app.include_router(settings_router.router, prefix="/api/v1")
app.include_router(github_webhook_router.router)
app.include_router(reviews_ws_router.router)
app.mount("/metrics", make_asgi_app())
FastAPIInstrumentor.instrument_app(app)


# Composition-root wiring (Scaffold §16.2 Trap 2): app/main.py sits outside
# every layer in the import-linter contract, so it's the one place allowed
# to import both app.api.deps (to override its abstract dependencies) and
# app.repositories'/app.tools' concrete classes together.
async def _provide_user_repository(
    session: AsyncSession = Depends(deps.get_session),
) -> UserRepositoryPort:
    return SqlAlchemyUserRepository(session)


async def _provide_audit_log(
    session: AsyncSession = Depends(deps.get_session),
) -> AuditLogPort:
    return SqlAlchemyAuditLog(session)


async def _provide_repository_repository(
    session: AsyncSession = Depends(deps.get_session),
) -> RepositoryRepositoryPort:
    return SqlAlchemyRepositoryRepository(session)


async def _provide_review_repository(
    session: AsyncSession = Depends(deps.get_session),
) -> ReviewRepositoryPort:
    return SqlAlchemyReviewRepository(session)


async def _provide_feedback_repository(
    session: AsyncSession = Depends(deps.get_finding_tenant_scoped_session),
) -> FeedbackRepositoryPort:
    return SqlAlchemyFeedbackRepository(session)


async def _provide_repository_config_repository(
    session: AsyncSession = Depends(deps.get_tenant_scoped_session),
) -> RepositoryConfigRepositoryPort:
    return SqlAlchemyRepositoryConfigRepository(session)


async def _provide_review_repository_scoped(
    session: AsyncSession = Depends(deps.get_review_tenant_scoped_session),
) -> ReviewRepositoryPort:
    return SqlAlchemyReviewRepository(session)


async def _provide_finding_repository(
    session: AsyncSession = Depends(deps.get_session),
) -> FindingRepositoryPort:
    return SqlAlchemyFindingRepository(session)


async def _provide_finding_repository_scoped(
    session: AsyncSession = Depends(deps.get_review_tenant_scoped_session),
) -> FindingRepositoryPort:
    return SqlAlchemyFindingRepository(session)


async def _provide_review_task_repository_scoped(
    session: AsyncSession = Depends(deps.get_review_tenant_scoped_session),
) -> ReviewTaskRepositoryPort:
    return SqlAlchemyReviewTaskRepository(session)


async def _provide_llm_call_log_scoped(
    session: AsyncSession = Depends(deps.get_review_tenant_scoped_session),
) -> LLMCallLogPort:
    return SqlAlchemyLLMCallLog(session)


async def _provide_settings_repository(
    session: AsyncSession = Depends(deps.get_session),
) -> SettingsRepositoryPort:
    return SqlAlchemySettingsRepository(session)


async def _provide_stats_service(
    session: AsyncSession = Depends(deps.get_tenant_scoped_session),
) -> StatsServicePort:
    return StatsService(session)


async def _provide_task_queue() -> TaskQueuePort:
    assert _arq_pool is not None, "arq pool not initialized — lifespan didn't run"
    return ArqTaskQueue(_arq_pool)


async def _get_github_integration() -> GitHubIntegrationPort:
    assert (
        _github_integration is not None
    ), "GitHub integration not initialized — lifespan didn't run"
    return _github_integration


async def _provide_event_publisher() -> EventPublisherPort:
    assert (
        _event_publisher is not None
    ), "event publisher not initialized — lifespan didn't run"
    return _event_publisher


app.dependency_overrides[deps.get_user_repository] = _provide_user_repository
app.dependency_overrides[deps.get_audit_log] = _provide_audit_log
app.dependency_overrides[deps.get_repository_repository] = (
    _provide_repository_repository
)
app.dependency_overrides[deps.get_review_repository] = _provide_review_repository
app.dependency_overrides[deps.get_review_repository_scoped] = (
    _provide_review_repository_scoped
)
app.dependency_overrides[deps.get_feedback_repository] = _provide_feedback_repository
app.dependency_overrides[deps.get_finding_repository] = _provide_finding_repository
app.dependency_overrides[deps.get_finding_repository_scoped] = (
    _provide_finding_repository_scoped
)
app.dependency_overrides[deps.get_review_task_repository_scoped] = (
    _provide_review_task_repository_scoped
)
app.dependency_overrides[deps.get_llm_call_log_scoped] = _provide_llm_call_log_scoped
app.dependency_overrides[deps.get_settings_repository] = _provide_settings_repository
app.dependency_overrides[deps.get_stats_service] = _provide_stats_service
app.dependency_overrides[deps.get_repository_config_repository] = (
    _provide_repository_config_repository
)
app.dependency_overrides[deps.get_task_queue] = _provide_task_queue
app.dependency_overrides[deps.get_github_integration] = _get_github_integration
app.dependency_overrides[deps.get_event_publisher] = _provide_event_publisher


@app.exception_handler(CRAError)
async def cra_error_handler(request: Request, exc: CRAError) -> JSONResponse:
    """Maps every CRAError subtype to an RFC 7807 problem+json body
    (SPEC §20.3), using the class-level http_status/error_code each
    subtype declares."""
    return JSONResponse(
        status_code=exc.http_status,
        media_type="application/problem+json",
        content={
            "type": exc.error_code,
            "title": exc.__class__.__name__,
            "status": exc.http_status,
            "detail": str(exc),
            "instance": str(request.url),
        },
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready")
async def health_ready() -> JSONResponse:
    """Distinct from `/health` (process-is-up liveness): this checks the
    app's actual dependencies (SPEC §15.4) — a load balancer/orchestrator
    should stop routing traffic here on `503` even though the process
    itself is still running."""
    settings = get_settings()
    checks: dict[str, str] = {}

    try:
        engine = create_async_engine(settings.database.app_dsn)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
        finally:
            await engine.dispose()
    except Exception:
        checks["database"] = "error"

    try:
        client: redis.Redis = redis.Redis.from_url(settings.redis.dsn)
        try:
            await client.ping()
            checks["redis"] = "ok"
        finally:
            await client.aclose()
    except Exception:
        checks["redis"] = "error"

    all_ok = all(v == "ok" for v in checks.values())
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={"status": "ok" if all_ok else "error", "checks": checks},
    )
