from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.core.entities.finding import Finding
from app.core.entities.review import Review


class ReviewCreateRequest(BaseModel):
    repository_id: UUID
    target: dict[str, Any]  # {"type": "pull_request"|"repository"|"file_set", ...}
    incremental: bool = False
    options: dict[str, Any] = {}


class ReviewProgress(BaseModel):
    stage: str
    completed_engines: int
    total_engines: int


class ReviewStatusResponse(BaseModel):
    review_id: UUID
    status: str
    progress: ReviewProgress
    findings_count: int
    started_at: datetime
    completed_at: datetime | None = None

    @classmethod
    def from_entity(
        cls, review: Review, *, progress: ReviewProgress, findings_count: int
    ) -> "ReviewStatusResponse":
        return cls(
            review_id=review.id,
            status=review.status.value,
            progress=progress,
            findings_count=findings_count,
            started_at=review.started_at,
            completed_at=review.completed_at,
        )


class ReviewSummary(BaseModel):
    review_id: UUID
    status: str
    target: str
    findings_count: int
    repository: str
    started_at: datetime

    @classmethod
    def from_entity(
        cls, review: Review, *, findings_count: int, repository: str
    ) -> "ReviewSummary":
        target = (
            f"PR#{review.pull_request_number}"
            if review.pull_request_number is not None
            else review.branch or review.target_type.value
        )
        return cls(
            review_id=review.id,
            status=review.status.value,
            target=target,
            findings_count=findings_count,
            repository=repository,
            started_at=review.started_at,
        )


class ReviewListResponse(BaseModel):
    items: list[ReviewSummary]
    page: int
    page_size: int
    total: int


class FindingResponse(BaseModel):
    finding_id: UUID
    severity: str
    category: str
    message: str
    file: str
    line_start: int
    line_end: int
    confidence: float
    suggested_patch: str | None
    status: str

    @classmethod
    def from_entity(cls, finding: Finding) -> "FindingResponse":
        return cls(
            finding_id=finding.id,
            severity=finding.severity.value,
            category=finding.category.value,
            message=finding.message,
            file=finding.file_path,
            line_start=finding.line_start,
            line_end=finding.line_end,
            confidence=finding.confidence_score,
            suggested_patch=finding.suggested_patch,
            status=finding.status.value,
        )


class FindingListResponse(BaseModel):
    items: list[FindingResponse]
    total: int


class ReviewTriggerResponse(BaseModel):
    review_id: UUID
    status: str
    created_at: datetime
    status_url: str


class ReportUsage(BaseModel):
    input_tokens: int
    output_tokens: int
    cost_usd: float


class ReviewReportResponse(BaseModel):
    review_id: UUID
    summary: str
    findings: list[FindingResponse]
    usage: ReportUsage
