from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ReviewTask:
    id: UUID
    review_id: UUID
    engine_id: str
    status: TaskStatus
    started_at: datetime
    step_count: int = 0
    trace: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    completed_at: datetime | None = None
