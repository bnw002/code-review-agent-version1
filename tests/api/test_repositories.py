from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import repositories as repositories_module
from app.core.entities.repository import Repository
from app.core.entities.user import User
from app.core.exceptions import CRAError
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.github_integration import GitHubIntegrationPort
from app.core.ports.repository_repository import RepositoryRepositoryPort
from app.main import cra_error_handler


class _FakeRepositoryRepository(RepositoryRepositoryPort):
    def __init__(self) -> None:
        self._repositories: list[Repository] = []

    async def create(self, repository: Repository) -> Repository:
        stored = Repository(
            id=uuid4(),
            owner=repository.owner,
            name=repository.name,
            default_branch=repository.default_branch,
            installation_id=repository.installation_id,
            created_at=datetime.now(UTC),
        )
        self._repositories.append(stored)
        return stored

    async def get(self, repository_id: UUID) -> Repository | None:
        return next((r for r in self._repositories if r.id == repository_id), None)

    async def get_by_owner_and_name(self, owner: str, name: str) -> Repository | None:
        return next(
            (r for r in self._repositories if r.owner == owner and r.name == name),
            None,
        )

    async def list_all(self, *, search: str | None = None) -> list[Repository]:
        return list(self._repositories)


class _FakeGitHubIntegration(GitHubIntegrationPort):
    def __init__(self, *, installed_ids: set[str]) -> None:
        self._installed_ids = installed_ids

    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        raise NotImplementedError

    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None:
        raise NotImplementedError

    async def get_installation_token(self, installation_id: str) -> str:
        if installation_id not in self._installed_ids:
            raise ValueError("App not installed")
        return "token"

    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]:
        raise NotImplementedError

    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]:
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


def _user(is_platform_admin: bool) -> User:
    return User(
        id=uuid4(),
        email="dev@example.com",
        display_name="Dev",
        created_at=datetime.now(UTC),
        is_platform_admin=is_platform_admin,
    )


def _build_app(
    *, current_user: User, installed_ids: set[str]
) -> tuple[FastAPI, _FakeRepositoryRepository]:
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(repositories_module.router, prefix="/api/v1")

    fake_repos = _FakeRepositoryRepository()
    app.dependency_overrides[deps.get_current_user] = lambda: current_user
    app.dependency_overrides[deps.get_repository_repository] = lambda: fake_repos
    app.dependency_overrides[deps.get_audit_log] = lambda: _FakeAuditLog()
    app.dependency_overrides[deps.get_github_integration] = lambda: (
        _FakeGitHubIntegration(installed_ids=installed_ids)
    )
    return app, fake_repos


def test_register_repository_succeeds_for_platform_admin() -> None:
    app, _ = _build_app(current_user=_user(True), installed_ids={"inst-1"})
    client = TestClient(app)

    response = client.post(
        "/api/v1/repositories",
        json={"owner": "acme", "name": "widgets", "installation_id": "inst-1"},
    )

    assert response.status_code == 201
    assert response.json()["owner"] == "acme"


def test_register_repository_rejected_for_non_admin() -> None:
    app, _ = _build_app(current_user=_user(False), installed_ids={"inst-1"})
    client = TestClient(app)

    response = client.post(
        "/api/v1/repositories",
        json={"owner": "acme", "name": "widgets", "installation_id": "inst-1"},
    )

    assert response.status_code == 403


def test_register_repository_app_not_installed_returns_422() -> None:
    app, _ = _build_app(current_user=_user(True), installed_ids=set())
    client = TestClient(app)

    response = client.post(
        "/api/v1/repositories",
        json={"owner": "acme", "name": "widgets", "installation_id": "not-installed"},
    )

    assert response.status_code == 422


def test_register_repository_duplicate_returns_409() -> None:
    app, _ = _build_app(current_user=_user(True), installed_ids={"inst-1"})
    client = TestClient(app)
    payload = {"owner": "acme", "name": "widgets", "installation_id": "inst-1"}

    first = client.post("/api/v1/repositories", json=payload)
    second = client.post("/api/v1/repositories", json=payload)

    assert first.status_code == 201
    assert second.status_code == 409


def test_list_repositories_returns_registered_repositories() -> None:
    app, _ = _build_app(current_user=_user(True), installed_ids={"inst-1"})
    client = TestClient(app)
    client.post(
        "/api/v1/repositories",
        json={"owner": "acme", "name": "widgets", "installation_id": "inst-1"},
    )

    response = client.get("/api/v1/repositories")

    assert response.status_code == 200
    assert len(response.json()["items"]) == 1
