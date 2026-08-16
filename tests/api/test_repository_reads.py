from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import repositories as repositories_module
from app.core.entities.repository import Repository
from app.core.entities.user import User
from app.core.exceptions import CRAError
from app.core.ports.github_integration import GitHubIntegrationPort
from app.core.ports.repository_repository import RepositoryRepositoryPort
from app.main import app as real_app
from app.main import cra_error_handler


class _FakeRepositoryRepository(RepositoryRepositoryPort):
    def __init__(self, repositories: list[Repository]) -> None:
        self._repositories = {r.id: r for r in repositories}

    async def create(self, repository: Repository) -> Repository:
        raise NotImplementedError

    async def get(self, repository_id: UUID) -> Repository | None:
        return self._repositories.get(repository_id)

    async def get_by_owner_and_name(self, owner: str, name: str) -> Repository | None:
        raise NotImplementedError

    async def list_all(self, *, search: str | None = None) -> list[Repository]:
        raise NotImplementedError


class _FakeGitHubIntegration(GitHubIntegrationPort):
    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        raise NotImplementedError

    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None:
        raise NotImplementedError

    async def get_installation_token(self, installation_id: str) -> str:
        raise NotImplementedError

    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]:
        return ["main", "release/2.4"]

    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]:
        return [
            {
                "number": 482,
                "title": "Fix retry backoff",
                "author": "jdoe",
                "branch": "fix/retry-backoff",
            }
        ]


class _FakeFailingGitHubIntegration(GitHubIntegrationPort):
    """Mirrors the real, previously-uncaught failure mode: a malformed
    GitHub App private key makes `jwt.encode` raise inside
    `get_installation_token`, which every other GitHub-integration
    method calls first — found by actually clicking through the
    dashboard against a real (dummy-credentialed) backend, not written
    from a hunch."""

    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        raise NotImplementedError

    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None:
        raise NotImplementedError

    async def get_installation_token(self, installation_id: str) -> str:
        raise ValueError("Could not parse the provided public key")

    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]:
        raise ValueError("Could not parse the provided public key")

    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]:
        raise ValueError("Could not parse the provided public key")


def _user() -> User:
    return User(
        id=uuid4(),
        email="dev@example.com",
        display_name="Dev",
        created_at=datetime.now(UTC),
        is_platform_admin=False,
    )


def _repository() -> Repository:
    return Repository(
        id=uuid4(),
        owner="acme",
        name="widgets",
        default_branch="main",
        installation_id="inst-1",
        created_at=datetime.now(UTC),
    )


def test_list_branches_returns_items_from_github_integration() -> None:
    repository = _repository()
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(repositories_module.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_current_user] = lambda: _user()
    app.dependency_overrides[deps.get_repository_repository] = (
        lambda: _FakeRepositoryRepository([repository])
    )
    app.dependency_overrides[deps.get_github_integration] = (
        lambda: _FakeGitHubIntegration()
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/repositories/{repository.id}/branches")

    assert response.status_code == 200
    assert response.json() == {"items": ["main", "release/2.4"]}


def test_list_branches_404_for_unregistered_repository() -> None:
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(repositories_module.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_current_user] = lambda: _user()
    app.dependency_overrides[deps.get_repository_repository] = (
        lambda: _FakeRepositoryRepository([])
    )
    app.dependency_overrides[deps.get_github_integration] = (
        lambda: _FakeGitHubIntegration()
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/repositories/{uuid4()}/branches")

    assert response.status_code == 404


def test_list_pull_requests_returns_items_from_github_integration() -> None:
    repository = _repository()
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(repositories_module.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_current_user] = lambda: _user()
    app.dependency_overrides[deps.get_repository_repository] = (
        lambda: _FakeRepositoryRepository([repository])
    )
    app.dependency_overrides[deps.get_github_integration] = (
        lambda: _FakeGitHubIntegration()
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/repositories/{repository.id}/pull-requests")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "number": 482,
                "title": "Fix retry backoff",
                "author": "jdoe",
                "branch": "fix/retry-backoff",
            }
        ]
    }


def test_list_pull_requests_branch_defaults_to_none_when_integration_omits_it() -> None:
    """The MCP-primary path is an external server this codebase doesn't
    control, so it isn't guaranteed to supply `branch` the way our own
    REST fallback always does — the route must not KeyError on a PR dict
    that simply lacks the field."""

    class _FakeGitHubIntegrationNoBranch(GitHubIntegrationPort):
        async def get_pull_request_diff(
            self, installation_id: str, owner: str, repo: str, pr_number: int
        ) -> str:
            raise NotImplementedError

        async def post_review_comment(
            self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
        ) -> None:
            raise NotImplementedError

        async def get_installation_token(self, installation_id: str) -> str:
            raise NotImplementedError

        async def list_branches(
            self, installation_id: str, owner: str, repo: str
        ) -> list[str]:
            raise NotImplementedError

        async def list_pull_requests(
            self, installation_id: str, owner: str, repo: str, *, state: str = "open"
        ) -> list[dict[str, str | int]]:
            return [{"number": 9, "title": "No branch info", "author": "mcp-user"}]

    repository = _repository()
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(repositories_module.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_current_user] = lambda: _user()
    app.dependency_overrides[deps.get_repository_repository] = (
        lambda: _FakeRepositoryRepository([repository])
    )
    app.dependency_overrides[deps.get_github_integration] = (
        lambda: _FakeGitHubIntegrationNoBranch()
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/repositories/{repository.id}/pull-requests")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "number": 9,
                "title": "No branch info",
                "author": "mcp-user",
                "branch": None,
            }
        ]
    }


def test_list_branches_degrades_to_empty_when_github_integration_fails() -> None:
    repository = _repository()
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(repositories_module.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_current_user] = lambda: _user()
    app.dependency_overrides[deps.get_repository_repository] = (
        lambda: _FakeRepositoryRepository([repository])
    )
    app.dependency_overrides[deps.get_github_integration] = (
        lambda: _FakeFailingGitHubIntegration()
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/repositories/{repository.id}/branches")

    assert response.status_code == 200
    assert response.json() == {"items": []}


def test_list_pull_requests_degrades_to_empty_when_github_integration_fails() -> None:
    repository = _repository()
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(repositories_module.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_current_user] = lambda: _user()
    app.dependency_overrides[deps.get_repository_repository] = (
        lambda: _FakeRepositoryRepository([repository])
    )
    app.dependency_overrides[deps.get_github_integration] = (
        lambda: _FakeFailingGitHubIntegration()
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/repositories/{repository.id}/pull-requests")

    assert response.status_code == 200
    assert response.json() == {"items": []}


def test_get_repository_stats_against_real_database_returns_zero_state() -> None:
    """Uses the real app (real DB-backed `get_tenant_scoped_session` /
    `StatsService`) — only `get_current_user` is faked, since exercising
    the actual RLS-scoped query path is the point (`StatsService` itself
    is covered in more depth by `tests/integration/test_stats_service.py`)."""
    real_app.dependency_overrides[deps.get_current_user] = lambda: _user()
    try:
        client = TestClient(real_app)
        repository_id = uuid4()

        response = client.get(f"/api/v1/repositories/{repository_id}/stats")

        assert response.status_code == 200
        body = response.json()
        assert body["findings_by_category"] == {}
        assert body["acceptance_rate"] is None
        assert body["window_days"] == 90
    finally:
        del real_app.dependency_overrides[deps.get_current_user]
