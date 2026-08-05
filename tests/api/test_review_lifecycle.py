from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import reviews as reviews_module
from app.core.entities.finding import Finding, FindingCategory, FindingSeverity
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.entities.review_task import ReviewTask, TaskStatus
from app.core.entities.user import User
from app.core.exceptions import CRAError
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


def _user() -> User:
    return User(
        id=uuid4(),
        email="dev@example.com",
        display_name="Dev",
        created_at=datetime.now(UTC),
        is_platform_admin=True,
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
) -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(reviews_module.router, prefix="/api/v1")

    app.dependency_overrides[deps.get_current_user] = lambda: _user()
    app.dependency_overrides[deps.get_review_repository] = lambda: review_repo
    app.dependency_overrides[deps.get_review_repository_scoped] = lambda: review_repo
    app.dependency_overrides[deps.get_finding_repository] = lambda: finding_repo
    app.dependency_overrides[deps.get_finding_repository_scoped] = lambda: finding_repo
    app.dependency_overrides[deps.get_review_task_repository_scoped] = (
        lambda: review_task_repo
    )
    app.dependency_overrides[deps.get_llm_call_log_scoped] = lambda: _FakeLLMCallLog()
    app.dependency_overrides[deps.get_task_queue] = lambda: task_queue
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
