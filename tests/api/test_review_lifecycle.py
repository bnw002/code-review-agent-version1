from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import reviews as reviews_module
from app.core.entities.finding import Finding, FindingCategory, FindingSeverity
from app.core.entities.repository import Repository
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.entities.review_task import ReviewTask, TaskStatus
from app.core.entities.user import User
from app.core.entities.user_repository_role import Role
from app.core.exceptions import CRAError, NotFoundError
from app.main import cra_error_handler


class _FakeReviewRepository:
    def __init__(self, reviews: list[Review] | None = None) -> None:
        self.created: list[Review] = []
        self._reviews = {r.id: r for r in (reviews or [])}

    async def create(self, review: Review) -> Review:
        self.created.append(review)
        self._reviews[review.id] = review
        return review

    async def get(self, review_id: UUID) -> Review | None:
        return self._reviews.get(review_id)

    async def update_status(self, review_id: UUID, status: ReviewStatus) -> None:
        raise NotImplementedError

    async def list_for_repository(self, repository_id: UUID) -> list[Review]:
        raise NotImplementedError

    async def find_by_pr_head_sha(
        self, repository_id: UUID, pull_request_number: int, head_sha: str
    ) -> Review | None:
        raise NotImplementedError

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
        items = [r for r in self._reviews.values() if r.repository_id == repository_id]
        return items, len(items)


class _FakeFindingRepository:
    def __init__(self, findings: list[Finding] | None = None) -> None:
        self._findings = findings or []

    async def create_many(self, findings: list[Finding]) -> list[Finding]:
        raise NotImplementedError

    async def list_for_review(
        self,
        review_id: UUID,
        *,
        severity: str | None = None,
        category: str | None = None,
        status: str | None = None,
    ) -> list[Finding]:
        results = [f for f in self._findings if f.review_id == review_id]
        if severity is not None:
            results = [f for f in results if f.severity.value == severity]
        if category is not None:
            results = [f for f in results if f.category.value == category]
        return results

    async def count_for_reviews(self, review_ids: list[UUID]) -> dict[UUID, int]:
        counts: dict[UUID, int] = {}
        for f in self._findings:
            if f.review_id in review_ids:
                counts[f.review_id] = counts.get(f.review_id, 0) + 1
        return counts


class _FakeReviewTaskRepository:
    def __init__(self, tasks: list[ReviewTask] | None = None) -> None:
        self._tasks = tasks or []

    async def create(self, review_id: UUID, engine_id: str) -> ReviewTask:
        raise NotImplementedError

    async def mark_running(self, task_id: UUID) -> None:
        raise NotImplementedError

    async def mark_completed(self, task_id: UUID) -> None:
        raise NotImplementedError

    async def mark_failed(self, task_id: UUID) -> None:
        raise NotImplementedError

    async def list_for_review(self, review_id: UUID) -> list[ReviewTask]:
        return [t for t in self._tasks if t.review_id == review_id]


class _FakeLLMCallLog:
    async def record(self, **kwargs: Any) -> None:
        raise NotImplementedError

    async def sum_usage_for_review(self, review_id: UUID) -> tuple[int, int, float]:
        return (100, 50, 0.05)


class _FakeTaskQueue:
    def __init__(self) -> None:
        self.enqueued: list[tuple[str, str, dict[str, Any]]] = []

    async def enqueue_job(
        self, job_name: str, *, queue_name: str, **kwargs: Any
    ) -> None:
        self.enqueued.append((job_name, queue_name, kwargs))


class _FakeRepositoryRepository:
    def __init__(self, repositories: list[Repository] | None = None) -> None:
        self._repositories = {r.id: r for r in (repositories or [])}

    async def create(self, repository: Repository) -> Repository:
        raise NotImplementedError

    async def get(self, repository_id: UUID) -> Repository | None:
        return self._repositories.get(repository_id)

    async def get_by_owner_and_name(
        self, owner: str, name: str
    ) -> Repository | None:
        raise NotImplementedError

    async def list_all(self, *, search: str | None = None) -> list[Repository]:
        raise NotImplementedError


class _FakeGitHubIntegration:
    def __init__(self, diff: str = "") -> None:
        self.diff = diff
        self.requested: list[tuple[str, str, str, int]] = []

    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        self.requested.append((installation_id, owner, repo, pr_number))
        return self.diff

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
        raise NotImplementedError


class _FakeUserRepository:
    def __init__(self, *, has_role: bool = False) -> None:
        self._has_role = has_role

    async def user_has_role(
        self, user_id: UUID, repository_id: UUID, role: Role
    ) -> bool:
        return self._has_role

    async def user_is_platform_admin(self, user_id: UUID) -> bool:
        raise NotImplementedError

    async def get_or_create_by_sso_subject(
        self, *, sso_subject: str, email: str, display_name: str
    ) -> User:
        raise NotImplementedError


class _FakeAuditLog:
    def __init__(self) -> None:
        self.recorded: list[dict[str, Any]] = []

    async def record(
        self,
        *,
        actor_id: UUID,
        event_type: str,
        repository_id: UUID | None,
        payload: dict[str, Any],
    ) -> None:
        self.recorded.append(
            {
                "actor_id": actor_id,
                "event_type": event_type,
                "repository_id": repository_id,
                "payload": payload,
            }
        )


def _user(*, is_platform_admin: bool = True) -> User:
    return User(
        id=uuid4(),
        email="dev@example.com",
        display_name="Dev",
        created_at=datetime.now(UTC),
        is_platform_admin=is_platform_admin,
    )


def _finding(
    review_id: UUID, *, severity: FindingSeverity = FindingSeverity.HIGH
) -> Finding:
    return Finding(
        id=uuid4(),
        review_id=review_id,
        category=FindingCategory.SECURITY,
        severity=severity,
        file_path="app/foo.py",
        line_start=1,
        line_end=2,
        message="a problem",
        confidence_score=0.9,
        created_at=datetime.now(UTC),
    )


def _review(
    *,
    repository_id: UUID | None = None,
    status: ReviewStatus = ReviewStatus.QUEUED,
) -> Review:
    return Review(
        id=uuid4(),
        repository_id=repository_id or uuid4(),
        requested_by=uuid4(),
        target_type=ReviewTargetType.PULL_REQUEST,
        status=status,
        started_at=datetime.now(UTC),
        pull_request_number=482,
    )


def _build_app(
    *,
    review_repo: _FakeReviewRepository,
    finding_repo: _FakeFindingRepository,
    review_task_repo: _FakeReviewTaskRepository,
    task_queue: _FakeTaskQueue,
    current_user: User | None = None,
    repository_repo: _FakeRepositoryRepository | None = None,
    github: _FakeGitHubIntegration | None = None,
    user_repo: _FakeUserRepository | None = None,
    audit_log: _FakeAuditLog | None = None,
) -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(reviews_module.router, prefix="/api/v1")

    resolved_user = current_user or _user()
    app.dependency_overrides[deps.get_current_user] = lambda: resolved_user
    app.dependency_overrides[deps.get_review_repository] = lambda: review_repo
    app.dependency_overrides[deps.get_review_repository_scoped] = lambda: review_repo
    app.dependency_overrides[deps.get_finding_repository] = lambda: finding_repo
    app.dependency_overrides[deps.get_finding_repository_scoped] = lambda: finding_repo
    app.dependency_overrides[deps.get_review_task_repository_scoped] = (
        lambda: review_task_repo
    )
    app.dependency_overrides[deps.get_llm_call_log_scoped] = lambda: _FakeLLMCallLog()
    app.dependency_overrides[deps.get_task_queue] = lambda: task_queue
    app.dependency_overrides[deps.get_repository_repository] = (
        lambda: repository_repo or _FakeRepositoryRepository()
    )
    app.dependency_overrides[deps.get_github_integration] = (
        lambda: github or _FakeGitHubIntegration()
    )
    app.dependency_overrides[deps.get_user_repository] = (
        lambda: user_repo or _FakeUserRepository()
    )
    app.dependency_overrides[deps.get_audit_log] = lambda: audit_log or _FakeAuditLog()

    # `resolve_repository_id_for_review` normally does an admin-session DB
    # lookup keyed on review_id — unavailable here, so it's overridden to
    # the fake review repo's own record of each review's repository_id,
    # the same information the real query would return.
    async def _resolve_repository_id(review_id: UUID) -> UUID:
        review = await review_repo.get(review_id)
        if review is None:
            raise NotFoundError(f"review {review_id} not found")
        return review.repository_id

    app.dependency_overrides[deps.resolve_repository_id_for_review] = (
        _resolve_repository_id
    )
    return app


def test_trigger_review_enqueues_pr_review_job_and_returns_202() -> None:
    review_repo = _FakeReviewRepository()
    task_queue = _FakeTaskQueue()
    app = _build_app(
        review_repo=review_repo,
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=task_queue,
    )
    client = TestClient(app)
    repository_id = uuid4()

    response = client.post(
        "/api/v1/reviews",
        json={
            "repository_id": str(repository_id),
            "target": {"type": "pull_request", "pr_number": 482},
        },
    )

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"
    assert body["status_url"] == f"/api/v1/reviews/{body['review_id']}"
    assert len(review_repo.created) == 1
    assert task_queue.enqueued == [
        (
            "run_pr_review",
            "reviews.pr",
            {
                "review_id": str(review_repo.created[0].id),
                "repository_id": str(repository_id),
            },
        )
    ]


def test_trigger_review_rejects_unsupported_target_type() -> None:
    app = _build_app(
        review_repo=_FakeReviewRepository(),
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
    )
    client = TestClient(app)

    response = client.post(
        "/api/v1/reviews",
        json={"repository_id": str(uuid4()), "target": {"type": "repository"}},
    )

    assert response.status_code == 400


def test_get_review_status_returns_progress_and_findings_count() -> None:
    review = _review(status=ReviewStatus.RUNNING)
    tasks = [
        ReviewTask(
            id=uuid4(),
            review_id=review.id,
            engine_id="security",
            status=TaskStatus.COMPLETED,
            started_at=datetime.now(UTC),
        ),
        ReviewTask(
            id=uuid4(),
            review_id=review.id,
            engine_id="performance",
            status=TaskStatus.RUNNING,
            started_at=datetime.now(UTC),
        ),
    ]
    findings = [_finding(review.id)]
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(findings),
        review_task_repo=_FakeReviewTaskRepository(tasks),
        task_queue=_FakeTaskQueue(),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews/{review.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "running"
    assert body["findings_count"] == 1
    assert body["progress"] == {
        "stage": "performance",
        "completed_engines": 1,
        "total_engines": 2,
    }


def test_get_review_status_404_for_unknown_review() -> None:
    app = _build_app(
        review_repo=_FakeReviewRepository(),
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews/{uuid4()}")

    assert response.status_code == 404


def test_list_reviews_returns_findings_count_per_item() -> None:
    repository_id = uuid4()
    review = _review(repository_id=repository_id, status=ReviewStatus.COMPLETED)
    findings = [_finding(review.id), _finding(review.id)]
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(findings),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews?repository_id={repository_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["findings_count"] == 2
    assert body["items"][0]["target"] == "PR#482"


def test_list_review_findings_filters_by_severity() -> None:
    review = _review(status=ReviewStatus.COMPLETED)
    findings = [
        _finding(review.id, severity=FindingSeverity.HIGH),
        _finding(review.id, severity=FindingSeverity.LOW),
    ]
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(findings),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews/{review.id}/findings?severity=high")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["severity"] == "high"
    assert body["items"][0]["finding_id"] == str(findings[0].id)


def test_get_review_report_markdown_format_for_completed_review() -> None:
    review = _review(status=ReviewStatus.COMPLETED)
    findings = [_finding(review.id)]
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(findings),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews/{review.id}/report")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "1 finding(s)" in response.text


def test_get_review_report_json_format_includes_usage() -> None:
    review = _review(status=ReviewStatus.COMPLETED)
    findings = [_finding(review.id)]
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(findings),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews/{review.id}/report?format=json")

    assert response.status_code == 200
    body = response.json()
    assert body["usage"] == {
        "input_tokens": 100,
        "output_tokens": 50,
        "cost_usd": 0.05,
    }
    assert len(body["findings"]) == 1


def test_get_review_report_409_when_review_not_finished() -> None:
    review = _review(status=ReviewStatus.RUNNING)
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews/{review.id}/report")

    assert response.status_code == 409


def test_list_reviews_includes_repository_and_started_at() -> None:
    repository_id = uuid4()
    repository = Repository(
        id=repository_id,
        owner="acme",
        name="widgets",
        default_branch="main",
        installation_id="inst-1",
        created_at=datetime.now(UTC),
    )
    review = _review(repository_id=repository_id, status=ReviewStatus.COMPLETED)
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
        repository_repo=_FakeRepositoryRepository([repository]),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews?repository_id={repository_id}")

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["repository"] == "acme/widgets"
    assert datetime.fromisoformat(item["started_at"].replace("Z", "+00:00")) == (
        review.started_at
    )


def test_list_reviews_empty_page_does_not_require_a_repository_lookup() -> None:
    # An unknown/empty repository_id still returns an empty page rather
    # than a new 404 — this iteration doesn't change that pre-existing
    # behavior, since there's no item to attach a repository name to.
    app = _build_app(
        review_repo=_FakeReviewRepository(),
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
        repository_repo=_FakeRepositoryRepository(),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews?repository_id={uuid4()}")

    assert response.status_code == 200
    assert response.json()["items"] == []


def test_rerun_review_creates_new_review_and_enqueues_job() -> None:
    repository_id = uuid4()
    original = _review(repository_id=repository_id, status=ReviewStatus.COMPLETED)
    review_repo = _FakeReviewRepository([original])
    task_queue = _FakeTaskQueue()
    app = _build_app(
        review_repo=review_repo,
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=task_queue,
        user_repo=_FakeUserRepository(has_role=True),
    )
    client = TestClient(app)

    response = client.post(f"/api/v1/reviews/{original.id}/rerun")

    assert response.status_code == 202
    body = response.json()
    assert body["review_id"] != str(original.id)
    assert body["status"] == "queued"
    assert len(review_repo.created) == 1
    rerun_id = review_repo.created[0].id
    assert review_repo.created[0].pull_request_number == original.pull_request_number
    assert review_repo.created[0].repository_id == repository_id
    assert task_queue.enqueued == [
        (
            "run_pr_review",
            "reviews.pr",
            {"review_id": str(rerun_id), "repository_id": str(repository_id)},
        )
    ]
    # The original row is untouched — rerun creates a new historical
    # record rather than mutating it (ADR-0001 item 5).
    assert review_repo._reviews[original.id] is original


def test_rerun_review_403_when_user_lacks_reviewer_role() -> None:
    original = _review(status=ReviewStatus.COMPLETED)
    review_repo = _FakeReviewRepository([original])
    audit_log = _FakeAuditLog()
    app = _build_app(
        review_repo=review_repo,
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
        current_user=_user(is_platform_admin=False),
        user_repo=_FakeUserRepository(has_role=False),
        audit_log=audit_log,
    )
    client = TestClient(app)

    response = client.post(f"/api/v1/reviews/{original.id}/rerun")

    assert response.status_code == 403
    assert review_repo.created == []
    assert len(audit_log.recorded) == 1
    assert audit_log.recorded[0]["event_type"] == "rbac_denied"


def test_rerun_review_404_for_unknown_review() -> None:
    app = _build_app(
        review_repo=_FakeReviewRepository(),
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
        user_repo=_FakeUserRepository(has_role=True),
    )
    client = TestClient(app)

    response = client.post(f"/api/v1/reviews/{uuid4()}/rerun")

    assert response.status_code == 404


_SAMPLE_DIFF = """diff --git a/app/foo.py b/app/foo.py
index 111..222 100644
--- a/app/foo.py
+++ b/app/foo.py
@@ -1,3 +1,3 @@
 def foo():
-    return 1
+    return 2
diff --git a/app/bar.py b/app/bar.py
index 333..444 100644
--- a/app/bar.py
+++ b/app/bar.py
@@ -1,2 +1,2 @@
-def bar(): pass
+def bar(): return None
"""


def test_get_review_diff_returns_unified_diff_for_file() -> None:
    repository_id = uuid4()
    repository = Repository(
        id=repository_id,
        owner="acme",
        name="widgets",
        default_branch="main",
        installation_id="inst-1",
        created_at=datetime.now(UTC),
    )
    review = _review(repository_id=repository_id, status=ReviewStatus.COMPLETED)
    github = _FakeGitHubIntegration(diff=_SAMPLE_DIFF)
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
        repository_repo=_FakeRepositoryRepository([repository]),
        github=github,
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews/{review.id}/files/app/foo.py/diff")

    assert response.status_code == 200
    assert "--- a/app/foo.py" in response.text
    assert "+++ b/app/foo.py" in response.text
    assert "app/bar.py" not in response.text
    assert github.requested == [
        ("inst-1", "acme", "widgets", review.pull_request_number)
    ]


def test_get_review_diff_404_when_file_not_in_diff() -> None:
    repository_id = uuid4()
    repository = Repository(
        id=repository_id,
        owner="acme",
        name="widgets",
        default_branch="main",
        installation_id="inst-1",
        created_at=datetime.now(UTC),
    )
    review = _review(repository_id=repository_id, status=ReviewStatus.COMPLETED)
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
        repository_repo=_FakeRepositoryRepository([repository]),
        github=_FakeGitHubIntegration(diff=_SAMPLE_DIFF),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews/{review.id}/files/does/not/exist.py/diff")

    assert response.status_code == 404


def test_get_review_diff_400_for_non_pr_review() -> None:
    review = Review(
        id=uuid4(),
        repository_id=uuid4(),
        requested_by=uuid4(),
        target_type=ReviewTargetType.REPOSITORY,
        status=ReviewStatus.COMPLETED,
        started_at=datetime.now(UTC),
        pull_request_number=None,
    )
    app = _build_app(
        review_repo=_FakeReviewRepository([review]),
        finding_repo=_FakeFindingRepository(),
        review_task_repo=_FakeReviewTaskRepository(),
        task_queue=_FakeTaskQueue(),
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/reviews/{review.id}/files/app/foo.py/diff")

    assert response.status_code == 400


def test_extract_file_diff_slices_the_matching_section_only() -> None:
    assert reviews_module._extract_file_diff(_SAMPLE_DIFF, "app/bar.py") is not None
    section = reviews_module._extract_file_diff(_SAMPLE_DIFF, "app/bar.py")
    assert section is not None
    assert "def bar()" in section
    assert "app/foo.py" not in section
    assert reviews_module._extract_file_diff(_SAMPLE_DIFF, "no/such/file.py") is None
