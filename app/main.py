from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.config.settings import get_settings
from app.core.exceptions import CRAError
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort
from app.repositories.audit_log_repository import SqlAlchemyAuditLog
from app.repositories.user_repository import SqlAlchemyUserRepository


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    get_settings()  # fail-fast on invalid config (SPEC §14.4)
    yield


app = FastAPI(title="Code Review Agent", lifespan=lifespan)


# Composition-root wiring (Scaffold §16.2 Trap 2): app/main.py sits outside
# every layer in the import-linter contract, so it's the one place allowed
# to import both app.api.deps (to override its abstract dependencies) and
# app.repositories' concrete SQLAlchemy classes together.
async def _provide_user_repository(
    session: AsyncSession = Depends(deps.get_session),
) -> UserRepositoryPort:
    return SqlAlchemyUserRepository(session)


async def _provide_audit_log(
    session: AsyncSession = Depends(deps.get_session),
) -> AuditLogPort:
    return SqlAlchemyAuditLog(session)


app.dependency_overrides[deps.get_user_repository] = _provide_user_repository
app.dependency_overrides[deps.get_audit_log] = _provide_audit_log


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
