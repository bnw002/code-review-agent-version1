import re
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import PlainTextResponse

from app.agents.report import ReportGenerator
from app.api import deps
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.entities.review_task import ReviewTask, TaskStatus
from app.core.entities.user import User
from app.core.entities.user_repository_role import Role
from app.core.exceptions import NotFoundError, PolicyError, ValidationError
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.finding_repository import FindingRepositoryPort
from app.core.ports.github_integration import GitHubIntegrationPort
from app.core.ports.llm_call_log import LLMCallLogPort
from app.core.ports.repository_repository import RepositoryRepositoryPort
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
from app.security.rbac import require_role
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


@router.post(
    "/{review_id}/rerun",
    response_model=ReviewTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
@require_role(Role.REVIEWER)
async def rerun_review(
    review_id: UUID,
    repository_id: UUID = Depends(deps.resolve_repository_id_for_review),
    reviews: ReviewRepositoryPort = Depends(deps.get_review_repository_scoped),
    task_queue: TaskQueuePort = Depends(deps.get_task_queue),
    current_user: User = Depends(deps.get_current_user),
    user_repository: UserRepositoryPort = Depends(deps.get_user_repository),
    audit_log: AuditLogPort = Depends(deps.get_audit_log),
) -> ReviewTriggerResponse:
    original = await reviews.get(review_id)
    if original is None:
        raise NotFoundError(f"review {review_id} not found")

    # A new Review row, not a mutation of the original — reviews are
    # immutable historical records (ADR-0001 item 5; SPEC FR-CORE-05).
    # "Rerun" means "review this target again," not "redo this review,"
    # so the field set mirrors trigger_review's own Review construction
    # exactly rather than copying every field off `original`.
    rerun = await reviews.create(
        Review(
            id=uuid7(),
            repository_id=original.repository_id,
            requested_by=current_user.id,
            target_type=original.target_type,
            status=ReviewStatus.QUEUED,
            started_at=datetime.now(UTC),
            pull_request_number=original.pull_request_number,
            branch=original.branch,
            incremental=original.incremental,
        )
    )
    await task_queue.enqueue_job(
        "run_pr_review",
        queue_name="reviews.pr",
        review_id=str(rerun.id),
        repository_id=str(rerun.repository_id),
    )
    return ReviewTriggerResponse(
        review_id=rerun.id,
        status=rerun.status.value,
        created_at=rerun.started_at,
        status_url=f"/api/v1/reviews/{rerun.id}",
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
    repositories: RepositoryRepositoryPort = Depends(deps.get_repository_repository),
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
    # `repository_id` is a single mandatory filter for this whole call (not
    # a per-row lookup) — every item in `items` already belongs to the same
    # repository, so one lookup covers the page, not a batch-by-review-id
    # join. Only fetched when there's something to label; an unknown
    # repository_id still degrades to an empty page (unchanged behavior),
    # not a new 404, since `items` would already be empty in that case.
    repository_name = ""
    if items:
        repository = await repositories.get(repository_id)
        if repository is not None:
            repository_name = f"{repository.owner}/{repository.name}"
    return ReviewListResponse(
        items=[
            ReviewSummary.from_entity(
                r, findings_count=counts.get(r.id, 0), repository=repository_name
            )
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


def _extract_file_diff(diff: str, file_path: str) -> str | None:
    """Slice one file's section out of a multi-file unified diff (the
    shape `GitHubIntegrationPort.get_pull_request_diff` returns). Each
    file's section starts at a `diff --git a/X b/Y` line and runs to the
    next one (or EOF); matched here on the unambiguous `--- a/<path>` /
    `+++ b/<path>` lines every such section carries, which — unlike the
    `diff --git` header — need no special-casing for added/deleted
    files (`/dev/null` on the missing side)."""
    sections = re.split(r"(?m)^(?=diff --git )", diff)
    markers = (f"--- a/{file_path}", f"+++ b/{file_path}")
    for section in sections:
        if any(line in markers for line in section.splitlines()):
            return section
    return None


@router.get("/{review_id}/files/{file_path:path}/diff", response_model=None)
async def get_review_diff(
    review_id: UUID,
    file_path: str,
    repository_id: UUID = Depends(deps.resolve_repository_id_for_review),
    reviews: ReviewRepositoryPort = Depends(deps.get_review_repository_scoped),
    repositories: RepositoryRepositoryPort = Depends(deps.get_repository_repository),
    github: GitHubIntegrationPort = Depends(deps.get_github_integration),
    current_user: User = Depends(deps.get_current_user),
) -> PlainTextResponse:
    review = await reviews.get(review_id)
    if review is None:
        raise NotFoundError(f"review {review_id} not found")
    if review.pull_request_number is None:
        raise ValidationError(
            "diff content is only available for pull-request reviews"
        )
    repository = await repositories.get(repository_id)
    if repository is None:
        raise NotFoundError(f"repository {repository_id} not found")

    # Deliberately not the fail-open-to-empty pattern app/api/v1/
    # repositories.py uses for list_branches/list_pull_requests: an empty
    # diff here would read as "this file has no changes," a misleading
    # answer to give on a GitHub-side failure. A GitHub error propagates
    # as-is (translated to GitHubServiceError/502 by the adapter's own
    # retry/circuit-breaker layer, SPEC §20.4) instead of being swallowed.
    # ADR-0001 item 4: no persisted diff exists (nothing writes one at
    # review time), so this always reflects the PR's current state on
    # GitHub, not a frozen snapshot from when the review ran.
    full_diff = await github.get_pull_request_diff(
        repository.installation_id,
        repository.owner,
        repository.name,
        review.pull_request_number,
    )
    file_diff = _extract_file_diff(full_diff, file_path)
    if file_diff is None:
        raise NotFoundError(f"no diff found for {file_path!r} in review {review_id}")
    return PlainTextResponse(file_diff, media_type="text/x-diff")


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
