from typing import Protocol

from app.core.entities.review_context import ReviewContext


class ContextBuilderPort(Protocol):
    async def build(self, ctx: ReviewContext) -> str: ...
