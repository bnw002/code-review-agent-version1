from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ReviewContext:
    review_id: UUID
    repository_id: UUID
    diff: str
    target_path: str | None = None
