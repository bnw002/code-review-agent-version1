from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import PlainTextResponse

from app.agents.report import ReportGenerator
from app.api import deps
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.entities.review_task import ReviewTask, TaskStatus
from app.core.entities.user import User
from app.core.exceptions import NotFoundError, PolicyError, ValidationError
from app.core.ports.finding_repository import FindingRepositoryPort
from app.core.ports.llm_call_log import LLMCallLogPort
from app.core.ports.review_repository import ReviewRepositoryPort
from app.core.ports.review_task_repository import ReviewTaskRepositoryPort
from app.core.ports.task_queue import TaskQueuePort
from app.models.dto.review import (
    FindingListResponse,
    FindingResponse,
    ReportUsage,
    ReviewCreateRequest,
    ReviewListResponse,
    ReviewProgress,
    ReviewReportResponse,
    ReviewStatusResponse,
    ReviewSummary,
    ReviewTriggerResponse,
)
from app.utils.ids import uuid7

router = APIRouter(prefix="/reviews", tags=["reviews"])

# Only the PR-review worker job (`run_pr_review`) is actually wired up
# (Epic P4) — repository-wide and file-set review pipelines are a
# distinct, unbuilt body of work (their own worker job functions don't
# exist), so triggering those target types here would enqueue a job arq
# has no registered function for. Rejected explicitly rather than
# silently accepted and silently dropped by the worker.
_SUPPORTED_TARGET_TYPES = (ReviewTargetType.PULL_REQUEST,)
_TERMINAL_STATUSES = (
    ReviewStatus.COMPLETED,
    ReviewStatus.FAILED,
    ReviewStatus.PARTIAL_TIMEOUT,
    ReviewStatus.PARTIAL_BUDGET_EXCEEDED,
)


def _compute_progress(review: Review, tasks: list[ReviewTask]) -> ReviewProgress:
    total_engines = len(tasks)
    completed_engines = sum(
        1 for t in tasks if t.status in (TaskStatus.COMPLETED, TaskStatus.FAILED)
    )
    if review.status in _TERMINAL_STATUSES:
        stage = "done"
    else:
        running = next((t for t in tasks if t.status == TaskStatus.RUNNING), None)
        stage = running.engine_id if running is not None else "queued"
    return ReviewProgress(
        stage=stage, completed_engines=completed_engines, total_engines=total_engines
    )


@router.post(
    "", response_model=ReviewTriggerResponse, status_code=status.HTTP_202_ACCEPTED
)
async def trigger_review(
    payload: ReviewCreateRequest,
    reviews: ReviewRepositoryPort = Depends(deps.get_review_repository),
    task_queue: TaskQueuePort = Depends(deps.get_task_queue),
    current_user: User = Depends(deps.get_current_user),
) -> ReviewTriggerResponse:
    target_type_raw = payload.target.get("type")
    if target_type_raw is None:
        raise ValidationError("target.type is required")
    try:
        target_type = ReviewTargetType(str(target_type_raw))
    except ValueError as exc:
        raise ValidationError(f"invalid target type: {target_type_raw!r}") from exc
    if target_type not in _SUPPORTED_TARGET_TYPES:
        raise ValidationError(
            f"target type {target_type.value!r} is not yet supported "
            "(only pull_request reviews have a worker job wired up)"
        )

    review = await reviews.create(
        Review(
            id=uuid7(),
            repository_id=payload.repository_id,
            requested_by=current_user.id,
            target_type=target_type,
            status=ReviewStatus.QUEUED,
            started_at=datetime.now(UTC),
            pull_request_number=payload.target.get("pr_number"),
            branch=payload.target.get("branch"),
            incremental=payload.incremental,
        )
    )
    await task_queue.enqueue_job(
        "run_pr_review",
        queue_name="reviews.pr",
        review_id=str(review.id),
        repository_id=str(review.repository_id),
    )
    return ReviewTriggerResponse(
        review_id=review.id,
        status=review.status.value,
        created_at=review.started_at,
        status_url=f"/api/v1/reviews/{review.id}",
    )


@router.get("/{review_id}", response_model=ReviewStatusResponse)
async def get_review_status(
    review_id: UUID,
    reviews: ReviewRepositoryPort = Depends(deps.get_review_repository_scoped),
    findings: FindingRepositoryPort = Depends(deps.get_finding_repository_scoped),
    review_tasks: ReviewTaskRepositoryPort = Depends(
        deps.get_review_task_repository_scoped
    ),
    current_user: User = Depends(deps.get_current_user),
) -> ReviewStatusResponse:
    review = await reviews.get(review_id)
    if review is None:
        raise NotFoundError(f"review {review_id} not found")
    tasks = await review_tasks.list_for_review(review_id)
    progress = _compute_progress(review, tasks)
    review_findings = await findings.list_for_review(review_id)
    return ReviewStatusResponse.from_entity(
        review, progress=progress, findings_count=len(review_findings)
    )


@router.get("", response_model=ReviewListResponse)
async def list_reviews(
    repository_id: UUID,
    branch: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    page: int = 1,
    page_size: int = 50,
    reviews: ReviewRepositoryPort = Depends(deps.get_review_repository),
    findings: FindingRepositoryPort = Depends(deps.get_finding_repository),
    current_user: User = Depends(deps.get_current_user),
) -> ReviewListResponse:
    if from_ is not None and to is not None and from_ > to:
        raise ValidationError("'from' must not be after 'to'")

    items, total = await reviews.list_filtered(
        repository_id,
        branch=branch,
        status=status_filter,
        started_from=from_,
        started_to=to,
        page=page,
        page_size=page_size,
    )
    counts = await findings.count_for_reviews([r.id for r in items])
    return ReviewListResponse(
        items=[
            ReviewSummary.from_entity(r, findings_count=counts.get(r.id, 0))
            for r in items
        ],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get("/{review_id}/findings", response_model=FindingListResponse)
async def list_review_findings(
    review_id: UUID,
    severity: str | None = None,
    category: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    reviews: ReviewRepositoryPort = Depends(deps.get_review_repository_scoped),
    findings: FindingRepositoryPort = Depends(deps.get_finding_repository_scoped),
    current_user: User = Depends(deps.get_current_user),
) -> FindingListResponse:
    if await reviews.get(review_id) is None:
        raise NotFoundError(f"review {review_id} not found")
    results = await findings.list_for_review(
        review_id, severity=severity, category=category, status=status_filter
    )
    return FindingListResponse(
        items=[FindingResponse.from_entity(f) for f in results], total=len(results)
    )


@router.get("/{review_id}/report", response_model=None)
async def get_review_report(
    review_id: UUID,
    format: str = "markdown",
    reviews: ReviewRepositoryPort = Depends(deps.get_review_repository_scoped),
    findings: FindingRepositoryPort = Depends(deps.get_finding_repository_scoped),
    call_log: LLMCallLogPort = Depends(deps.get_llm_call_log_scoped),
    report_generator: ReportGenerator = Depends(deps.get_report_generator),
    current_user: User = Depends(deps.get_current_user),
) -> PlainTextResponse | ReviewReportResponse:
    review = await reviews.get(review_id)
    if review is None:
        raise NotFoundError(f"review {review_id} not found")
    if review.status not in _TERMINAL_STATUSES:
        raise PolicyError("review has not finished", http_status=409)

    review_findings = await findings.list_for_review(review_id)
    markdown = await report_generator.generate(review, review_findings)
    if format != "json":
        return PlainTextResponse(markdown, media_type="text/markdown")

    input_tokens, output_tokens, cost_usd = await call_log.sum_usage_for_review(
        review_id
    )
    return ReviewReportResponse(
        review_id=review.id,
        summary=markdown,
        findings=[FindingResponse.from_entity(f) for f in review_findings],
        usage=ReportUsage(
            input_tokens=input_tokens, output_tokens=output_tokens, cost_usd=cost_usd
        ),
    )
