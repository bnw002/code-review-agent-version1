from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import findings as findings_module
from app.core.entities.feedback import Feedback, FeedbackAction
from app.core.entities.user import User
from app.core.entities.user_repository_role import Role, role_satisfies
from app.core.exceptions import CRAError
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.feedback_repository import FeedbackRepositoryPort
from app.main import cra_error_handler


class _FakeFeedbackRepository(FeedbackRepositoryPort):
    def __init__(self) -> None:
        self.appended: list[dict[str, Any]] = []

    async def append(
        self,
        *,
        finding_id: UUID,
        actor_id: UUID,
        action: FeedbackAction,
        note: str | None = None,
        edited_patch: str | None = None,
    ) -> Feedback:
        self.appended.append(
            {"finding_id": finding_id, "actor_id": actor_id, "action": action}
        )
        return Feedback(
            id=uuid4(),
            finding_id=finding_id,
            actor_id=actor_id,
            action=action,
            created_at=datetime.now(UTC),
            note=note,
            edited_patch=edited_patch,
        )

    async def recent_for_rule(
        self, repository_id: UUID, rule_id: str, *, limit: int = 100
    ) -> list[Feedback]:
        raise NotImplementedError


class _FakeAuditLog(AuditLogPort):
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
        self.records.append({"actor_id": actor_id, "event_type": event_type})


class _FakeUserRepository:
    def __init__(self, roles: dict[tuple[UUID, UUID], Role]) -> None:
        self._roles = roles

    async def user_has_role(
        self, user_id: UUID, repository_id: UUID, role: Role
    ) -> bool:
        actual = self._roles.get((user_id, repository_id))
        return actual is not None and role_satisfies(actual, role)

    async def get_or_create_by_sso_subject(
        self, *, sso_subject: str, email: str, display_name: str
    ) -> User:
        raise NotImplementedError


def _user() -> User:
    return User(
        id=uuid4(),
        email="dev@example.com",
        display_name="Dev",
        created_at=datetime.now(UTC),
        is_platform_admin=False,
    )


def _build_app(
    *,
    current_user: User,
    repository_id: UUID,
    roles: dict[tuple[UUID, UUID], Role],
    feedback_repository: _FakeFeedbackRepository,
) -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(findings_module.router, prefix="/api/v1")

    app.dependency_overrides[deps.get_current_user] = lambda: current_user
    app.dependency_overrides[deps.get_user_repository] = lambda: _FakeUserRepository(
        roles
    )
    app.dependency_overrides[deps.get_audit_log] = lambda: _FakeAuditLog()
    app.dependency_overrides[deps.get_feedback_repository] = lambda: feedback_repository
    # Bypasses the real admin-connection finding->repository lookup — this
    # test exercises the route's own logic (RBAC + feedback write), not
    # `resolve_repository_id_for_finding`'s SQL, which is covered instead
    # by an integration test against the real DB.
    app.dependency_overrides[deps.resolve_repository_id_for_finding] = (
        lambda: repository_id
    )
    return app


def test_reviewer_role_can_submit_feedback_and_gets_201() -> None:
    user = _user()
    repository_id = uuid4()
    finding_id = uuid4()
    feedback_repository = _FakeFeedbackRepository()
    app = _build_app(
        current_user=user,
        repository_id=repository_id,
        roles={(user.id, repository_id): Role.REVIEWER},
        feedback_repository=feedback_repository,
    )
    client = TestClient(app)

    response = client.post(
        f"/api/v1/findings/{finding_id}/feedback",
        json={"action": "reject", "note": "false positive, test-only key"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["finding_id"] == str(finding_id)
    assert body["action"] == "reject"
    assert len(feedback_repository.appended) == 1
    assert feedback_repository.appended[0]["action"] == FeedbackAction.REJECT


def test_viewer_role_is_forbidden_from_submitting_feedback() -> None:
    user = _user()
    repository_id = uuid4()
    finding_id = uuid4()
    feedback_repository = _FakeFeedbackRepository()
    app = _build_app(
        current_user=user,
        repository_id=repository_id,
        roles={(user.id, repository_id): Role.VIEWER},
        feedback_repository=feedback_repository,
    )
    client = TestClient(app)

    response = client.post(
        f"/api/v1/findings/{finding_id}/feedback",
        json={"action": "accept"},
    )

    assert response.status_code == 403
    assert feedback_repository.appended == []


def test_no_role_at_all_is_forbidden() -> None:
    user = _user()
    repository_id = uuid4()
    finding_id = uuid4()
    app = _build_app(
        current_user=user,
        repository_id=repository_id,
        roles={},
        feedback_repository=_FakeFeedbackRepository(),
    )
    client = TestClient(app)

    response = client.post(
        f"/api/v1/findings/{finding_id}/feedback",
        json={"action": "mute"},
    )

    assert response.status_code == 403
