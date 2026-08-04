from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class FindingCategory(StrEnum):
    SECURITY = "security"
    PERFORMANCE = "performance"
    DOCUMENTATION = "documentation"
    CODE_SMELL = "code_smell"
    DUPLICATION = "duplication"
    REFACTORING = "refactoring"


class FindingSeverity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class FindingStatus(StrEnum):
    OPEN = "open"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EDITED = "edited"
    MUTED = "muted"


@dataclass(frozen=True, slots=True)
class Finding:
    id: UUID
    review_id: UUID
    category: FindingCategory
    severity: FindingSeverity
    file_path: str
    line_start: int
    line_end: int
    message: str
    confidence_score: float
    created_at: datetime
    status: FindingStatus = FindingStatus.OPEN
    rule_id: str | None = None
    suggested_patch: str | None = None
    model_id: str | None = None
    prompt_id: str | None = None
    prompt_version: str | None = None
