from typing import Protocol

from app.core.entities.review_context import ReviewContext
from app.core.entities.task_graph import TaskGraph


class TaskPlannerPort(Protocol):
    async def plan(
        self, ctx: ReviewContext, available_engine_ids: list[str]
    ) -> TaskGraph: ...
