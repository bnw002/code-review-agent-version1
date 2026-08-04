from typing import Protocol

from app.core.entities.finding import Finding
from app.core.entities.review_context import ReviewContext


class ReviewEnginePort(Protocol):
    engine_id: str

    async def analyze(self, ctx: ReviewContext) -> list[Finding]: ...
