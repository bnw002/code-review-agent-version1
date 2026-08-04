from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class MemoryChunk:
    id: UUID
    repository_id: UUID
    chunk_type: str
    content: str
    embedding: tuple[float, ...]
    created_at: datetime
    source_ref: str | None = None
    use_count: int = 0
    last_used_at: datetime | None = None
