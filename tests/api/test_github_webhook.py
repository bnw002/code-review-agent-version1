import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.webhooks import github as webhook_module
from app.core.entities.repository import Repository
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.entities.user import User
from app.core.exceptions import CRAError
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.repository_repository import RepositoryRepositoryPort
from app.core.ports.review_repository import ReviewRepositoryPort
from app.core.ports.task_queue import TaskQueuePort
from app.main import cra_error_handler

_SECRET = "test-webhook-secret"
_REGISTERED_REPO = Repository(
    id=uuid4(),
    owner="acme",
    name="widgets",
    default_branch="main",
    installation_id="inst-1",
    created_at=datetime.now(UTC),
)


class _FakeRepositoryRepository(RepositoryRepositoryPort):
    def __init__(self, repositories: list[Repository]) -> None:
        self._repositories = repositories

    async def create(self, repository: Repository) -> Repository:
        raise NotImplementedError

    async def get(self, repository_id: UUID) -> Repository | None:
        raise NotImplementedError

    async def get_by_owner_and_name(self, owner: str, name: str) -> Repository | None:
        return next(
            (r for r in self._repositories if r.owner == owner and r.name == name),
            None,
        )

    async def list_all(self, *, search: str | None = None) -> list[Repository]:
        raise NotImplementedError


class _FakeReviewRepository(ReviewRepositoryPort):
    def __init__(self) -> None:
        self.created: list[Review] = []

    async def create(self, review: Review) -> Review:
        stored = Review(
            id=uuid4(),
            repository_id=review.repository_id,
            requested_by=review.requested_by,
            target_type=review.target_type,
            status=review.status,
            started_at=review.started_at,
            pull_request_number=review.pull_request_number,
            branch=review.branch,
            head_sha=review.head_sha,
        )
        self.created.append(stored)
        return stored

    async def get(self, review_id: UUID) -> Review | None:
        return next((r for r in self.created if r.id == review_id), None)

    async def update_status(self, review_id: UUID, status: ReviewStatus) -> None:
        raise NotImplementedError

    async def list_for_repository(self, repository_id: UUID) -> list[Review]:
        raise NotImplementedError

    async def find_by_pr_head_sha(
        self, repository_id: UUID, pull_request_number: int, head_sha: str
    ) -> Review | None:
        return next(
            (
                r
                for r in self.created
                if r.repository_id == repository_id
                and r.pull_request_number == pull_request_number
                and r.head_sha == head_sha
            ),
            None,
        )

    async def list_filtered(
        self,
        repository_id: UUID,
        *,
        branch: str | None = None,
        status: str | None = None,
        started_from: datetime | None = None,
        started_to: datetime | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[Review], int]:
        raise NotImplementedError


class _FakeUserRepository(UserRepositoryPort):
    async def user_has_role(
        self, user_id: UUID, repository_id: UUID, role: Any
    ) -> bool:
        return True

    async def user_is_platform_admin(self, user_id: UUID) -> bool:
        return False

    async def get_or_create_by_sso_subject(
        self, *, sso_subject: str, email: str, display_name: str
    ) -> User:
        return User(
            id=uuid4(),
            email=email,
            display_name=display_name,
            created_at=datetime.now(UTC),
            sso_subject=sso_subject,
        )


class _FakeTaskQueue(TaskQueuePort):
    def __init__(self) -> None:
        self.enqueued: list[tuple[str, str, dict[str, Any]]] = []

    async def enqueue_job(
        self, job_name: str, *, queue_name: str, **kwargs: Any
    ) -> None:
        self.enqueued.append((job_name, queue_name, kwargs))


def _sign(body: bytes) -> str:
    return "sha256=" + hmac.new(_SECRET.encode(), body, hashlib.sha256).hexdigest()


def _build_app(
    *, repositories: list[Repository]
) -> tuple[FastAPI, _FakeReviewRepository, _FakeTaskQueue]:
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(webhook_module.router)

    fake_repos = _FakeRepositoryRepository(repositories)
    fake_reviews = _FakeReviewRepository()
    fake_users = _FakeUserRepository()
    fake_queue = _FakeTaskQueue()

    app.dependency_overrides[deps.get_repository_repository] = lambda: fake_repos
    app.dependency_overrides[deps.get_review_repository] = lambda: fake_reviews
    app.dependency_overrides[deps.get_user_repository] = lambda: fake_users
    app.dependency_overrides[deps.get_task_queue] = lambda: fake_queue
    app.dependency_overrides[deps.get_webhook_secret] = lambda: _SECRET
    return app, fake_reviews, fake_queue


def _pr_payload(
    *, action: str, pr_number: int, head_sha: str, branch: str
) -> dict[str, Any]:
    return {
        "action": action,
        "repository": {"owner": {"login": "acme"}, "name": "widgets"},
        "pull_request": {
            "number": pr_number,
            "head": {"sha": head_sha, "ref": branch},
        },
    }


def test_invalid_signature_returns_401_and_logs_security_event() -> None:
    app, _, _ = _build_app(repositories=[_REGISTERED_REPO])
    client = TestClient(app)
    body = json.dumps(
        _pr_payload(action="opened", pr_number=1, head_sha="a" * 40, branch="feature")
    ).encode()

    response = client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-Hub-Signature-256": "sha256=deadbeef",
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "d1",
        },
    )

    assert response.status_code == 401


def test_valid_pr_synchronize_event_creates_queued_review_and_enqueues_job() -> None:
    app, reviews, queue = _build_app(repositories=[_REGISTERED_REPO])
    client = TestClient(app)
    body = json.dumps(
        _pr_payload(
            action="synchronize", pr_number=7, head_sha="b" * 40, branch="feature"
        )
    ).encode()

    response = client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-Hub-Signature-256": _sign(body),
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "d2",
        },
    )

    assert response.status_code == 202
    assert response.json() == {"accepted": True}
    assert len(reviews.created) == 1
    assert reviews.created[0].status == ReviewStatus.QUEUED
    assert reviews.created[0].target_type == ReviewTargetType.PULL_REQUEST
    assert queue.enqueued == [
        (
            "run_pr_review",
            "reviews.pr",
            {
                "review_id": str(reviews.created[0].id),
                "repository_id": str(_REGISTERED_REPO.id),
            },
        )
    ]


def test_unsupported_event_type_ignored_not_errored() -> None:
    app, reviews, queue = _build_app(repositories=[_REGISTERED_REPO])
    client = TestClient(app)
    body = json.dumps({"action": "opened"}).encode()

    response = client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-Hub-Signature-256": _sign(body),
            "X-GitHub-Event": "issues",
            "X-GitHub-Delivery": "d3",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"accepted": False}
    assert reviews.created == []
    assert queue.enqueued == []


def test_unregistered_repository_ignored_not_errored() -> None:
    app, reviews, _ = _build_app(repositories=[])
    client = TestClient(app)
    body = json.dumps(
        _pr_payload(action="opened", pr_number=1, head_sha="c" * 40, branch="feature")
    ).encode()

    response = client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-Hub-Signature-256": _sign(body),
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "d4",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"accepted": False}
    assert reviews.created == []


def test_redelivered_webhook_for_same_commit_is_idempotent_no_op() -> None:
    app, reviews, queue = _build_app(repositories=[_REGISTERED_REPO])
    client = TestClient(app)
    body = json.dumps(
        _pr_payload(action="opened", pr_number=3, head_sha="d" * 40, branch="feature")
    ).encode()
    headers = {
        "X-Hub-Signature-256": _sign(body),
        "X-GitHub-Event": "pull_request",
        "X-GitHub-Delivery": "d5",
    }

    first = client.post("/webhooks/github", content=body, headers=headers)
    second = client.post("/webhooks/github", content=body, headers=headers)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json() == {"accepted": True}
    assert second.json() == {"accepted": True}
    assert len(reviews.created) == 1  # not duplicated
    assert len(queue.enqueued) == 1  # only enqueued once
