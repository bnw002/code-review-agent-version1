from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class ReviewStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL_TIMEOUT = "partial_timeout"
    PARTIAL_BUDGET_EXCEEDED = "partial_budget_exceeded"


class ReviewTargetType(StrEnum):
    PULL_REQUEST = "pull_request"
    REPOSITORY = "repository"
    FILE_SET = "file_set"


@dataclass(frozen=True, slots=True)
class Review:
    id: UUID
    repository_id: UUID
    requested_by: UUID
    target_type: ReviewTargetType
    status: ReviewStatus
    started_at: datetime
    pull_request_number: int | None = None
    branch: str | None = None
    incremental: bool = False
    prompt_snapshot_version: str | None = None
    memory_snapshot_ref: str | None = None
    completed_at: datetime | None = None
    cost_usd: float = 0.0
    finding_ids: tuple[UUID, ...] = field(default_factory=tuple)
