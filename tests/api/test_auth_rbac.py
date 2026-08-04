from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.entities.user import User
from app.core.entities.user_repository_role import Role, role_satisfies
from app.core.exceptions import CRAError, UnauthorizedError
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort
from app.main import cra_error_handler
from app.security.rbac import require_role


class FakeUserRepository(UserRepositoryPort):
    def __init__(
        self, roles: dict[tuple[UUID, UUID], Role], admins: set[UUID] | None = None
    ) -> None:
        self._roles = roles
        self._admins = admins or set()

    async def user_has_role(
        self, user_id: UUID, repository_id: UUID, role: Role
    ) -> bool:
        actual = self._roles.get((user_id, repository_id))
        return actual is not None and role_satisfies(actual, role)

    async def user_is_platform_admin(self, user_id: UUID) -> bool:
        return user_id in self._admins

    async def get_or_create_by_sso_subject(
        self, *, sso_subject: str, email: str, display_name: str
    ) -> User:
        raise NotImplementedError("not exercised by these tests")


class FakeAuditLog(AuditLogPort):
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    async def record(
        self,
        *,
        actor_id: UUID,
        event_type: str,
        repository_id: UUID | None,
        payload: dict[str, Any],
    ) -> None:
        self.records.append(
            {
                "actor_id": actor_id,
                "event_type": event_type,
                "repository_id": repository_id,
                "payload": payload,
            }
        )


def _build_app(
    *,
    user_repository: UserRepositoryPort,
    audit_log: AuditLogPort,
    authenticated_user: User | None,
) -> FastAPI:
    """A throwaway app exercising get_current_user/require_role directly —
    no real business route exists yet (those land in Epic P3+); this is
    the P2 acceptance-criterion check for the shared auth/RBAC primitives
    themselves (Plan CRA-P2-04)."""
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]

    async def _get_current_user() -> User:
        if authenticated_user is None:
            raise UnauthorizedError("missing or malformed Authorization header")
        return authenticated_user

    async def _get_user_repository() -> UserRepositoryPort:
        return user_repository

    async def _get_audit_log() -> AuditLogPort:
        return audit_log

    @app.get("/repos/{repository_id}/admin-only")
    @require_role(Role.ADMIN)
    async def admin_only(
        repository_id: UUID,
        current_user: User = Depends(_get_current_user),
        user_repository: UserRepositoryPort = Depends(_get_user_repository),
        audit_log: AuditLogPort = Depends(_get_audit_log),
    ) -> dict[str, str]:
        return {"status": "ok"}

    return app


def _user(is_platform_admin: bool = False) -> User:
    return User(
        id=uuid4(),
        email="dev@example.com",
        display_name="Dev",
        created_at=datetime.now(UTC),
        is_platform_admin=is_platform_admin,
    )


def test_unauthenticated_request_returns_401() -> None:
    app = _build_app(
        user_repository=FakeUserRepository({}),
        audit_log=FakeAuditLog(),
        authenticated_user=None,
    )
    client = TestClient(app)

    response = client.get(f"/repos/{uuid4()}/admin-only")

    assert response.status_code == 401


def test_forbidden_request_returns_403_and_audit_row() -> None:
    repository_id = uuid4()
    user = _user()
    audit_log = FakeAuditLog()
    # No role granted at all on this repository.
    app = _build_app(
        user_repository=FakeUserRepository({}),
        audit_log=audit_log,
        authenticated_user=user,
    )
    client = TestClient(app)

    response = client.get(f"/repos/{repository_id}/admin-only")

    assert response.status_code == 403
    assert len(audit_log.records) == 1
    assert audit_log.records[0]["actor_id"] == user.id
    assert audit_log.records[0]["event_type"] == "rbac_denied"
    assert audit_log.records[0]["repository_id"] == repository_id


def test_admin_role_in_one_repository_does_not_grant_it_in_another() -> None:
    """FR-CORE-07: a role grant is per-repository, never global."""
    repository_a = uuid4()
    repository_b = uuid4()
    user = _user()
    user_repository = FakeUserRepository({(user.id, repository_a): Role.ADMIN})
    audit_log = FakeAuditLog()
    app = _build_app(
        user_repository=user_repository, audit_log=audit_log, authenticated_user=user
    )
    client = TestClient(app)

    granted = client.get(f"/repos/{repository_a}/admin-only")
    denied = client.get(f"/repos/{repository_b}/admin-only")

    assert granted.status_code == 200
    assert denied.status_code == 403
    assert len(audit_log.records) == 1  # only the denied attempt logs


def test_platform_admin_bypasses_per_repository_role_check() -> None:
    user = _user(is_platform_admin=True)
    app = _build_app(
        user_repository=FakeUserRepository({}),
        audit_log=FakeAuditLog(),
        authenticated_user=user,
    )
    client = TestClient(app)

    response = client.get(f"/repos/{uuid4()}/admin-only")

    assert response.status_code == 200
