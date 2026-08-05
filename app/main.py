from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.api.v1 import findings as findings_router
from app.api.v1 import repositories as repositories_router
from app.api.v1 import repository_config as repository_config_router
from app.api.webhooks import github as github_webhook_router
from app.config.settings import get_settings
from app.core.exceptions import CRAError
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.feedback_repository import FeedbackRepositoryPort
from app.core.ports.github_integration import GitHubIntegrationPort
from app.core.ports.repository_config_repository import RepositoryConfigRepositoryPort
from app.core.ports.repository_repository import RepositoryRepositoryPort
from app.core.ports.review_repository import ReviewRepositoryPort
from app.core.ports.task_queue import TaskQueuePort
from app.repositories.audit_log_repository import SqlAlchemyAuditLog
from app.repositories.feedback_repository import SqlAlchemyFeedbackRepository
from app.repositories.repository_config_repository import (
    SqlAlchemyRepositoryConfigRepository,
)
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository
from app.repositories.user_repository import SqlAlchemyUserRepository
from app.tools.github.integration import GitHubIntegration
from app.tools.github.rest_client import GithubRestClient
from app.tools.mcp.gateway import MCPGateway
from app.tools.queue.arq_queue import ArqTaskQueue

_arq_pool: ArqRedis | None = None
_github_integration: GitHubIntegrationPort | None = None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    global _arq_pool, _github_integration
    settings = get_settings()  # fail-fast on invalid config (SPEC §14.4)
    _arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis.dsn))
    mcp = MCPGateway(
        server_url=settings.mcp.server_url, timeout_s=settings.mcp.timeout_s
    )
    rest_fallback = GithubRestClient(
        base_url=settings.github.api_base_url,
        app_id=settings.github.app_id,
        private_key=settings.github.private_key.get_secret_value(),
    )
    _github_integration = GitHubIntegration(mcp, rest_fallback)
    yield
    if _arq_pool is not None:
        await _arq_pool.close()


app = FastAPI(title="Code Review Agent", lifespan=lifespan)
app.include_router(repositories_router.router, prefix="/api/v1")
app.include_router(repository_config_router.router, prefix="/api/v1")
app.include_router(findings_router.router, prefix="/api/v1")
app.include_router(github_webhook_router.router)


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


async def _provide_task_queue() -> TaskQueuePort:
    assert _arq_pool is not None, "arq pool not initialized — lifespan didn't run"
    return ArqTaskQueue(_arq_pool)


async def _get_github_integration() -> GitHubIntegrationPort:
    assert (
        _github_integration is not None
    ), "GitHub integration not initialized — lifespan didn't run"
    return _github_integration


app.dependency_overrides[deps.get_user_repository] = _provide_user_repository
app.dependency_overrides[deps.get_audit_log] = _provide_audit_log
app.dependency_overrides[deps.get_repository_repository] = (
    _provide_repository_repository
)
app.dependency_overrides[deps.get_review_repository] = _provide_review_repository
app.dependency_overrides[deps.get_feedback_repository] = _provide_feedback_repository
app.dependency_overrides[deps.get_repository_config_repository] = (
    _provide_repository_config_repository
)
app.dependency_overrides[deps.get_task_queue] = _provide_task_queue
app.dependency_overrides[deps.get_github_integration] = _get_github_integration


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
