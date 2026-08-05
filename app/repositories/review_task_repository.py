from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.review_task import ReviewTask, TaskStatus
from app.core.ports.review_task_repository import ReviewTaskRepositoryPort
from app.models.orm.review_task import ReviewTaskORM


def _to_entity(row: ReviewTaskORM) -> ReviewTask:
    return ReviewTask(
        id=row.id,
        review_id=row.review_id,
        engine_id=row.engine_id,
        status=TaskStatus(row.status),
        started_at=row.started_at,
        step_count=row.step_count,
        trace=tuple(row.trace),
        completed_at=row.completed_at,
    )


class SqlAlchemyReviewTaskRepository(ReviewTaskRepositoryPort):
    """No self-scoping here (unlike `SqlAlchemyReviewRepository`'s
    repository_id-bearing methods): `review_task` is scoped transitively
    through `review_id` (RLS's 1-hop-subquery tier), and every call site
    of this repository runs inside the worker's already-tenant-scoped
    session (`app/worker.py` sets the GUC once at job start) — there is
    no opaque-ID-only entry point into this repository the way
    `SqlAlchemyReviewRepository.get()` has."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, review_id: UUID, engine_id: str) -> ReviewTask:
        row = ReviewTaskORM(
            review_id=review_id,
            engine_id=engine_id,
            status=TaskStatus.PENDING,
            started_at=datetime.now(UTC),
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_entity(row)

    async def _mark(self, task_id: UUID, status: TaskStatus) -> None:
        row = await self._session.get(ReviewTaskORM, task_id)
        if row is None:
            return
        row.status = status
        if status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
            row.completed_at = datetime.now(UTC)
        await self._session.commit()

    async def mark_running(self, task_id: UUID) -> None:
        await self._mark(task_id, TaskStatus.RUNNING)

    async def mark_completed(self, task_id: UUID) -> None:
        await self._mark(task_id, TaskStatus.COMPLETED)

    async def mark_failed(self, task_id: UUID) -> None:
        await self._mark(task_id, TaskStatus.FAILED)

    async def list_for_review(self, review_id: UUID) -> list[ReviewTask]:
        result = await self._session.execute(
            select(ReviewTaskORM)
            .where(ReviewTaskORM.review_id == review_id)
            .order_by(ReviewTaskORM.started_at)
        )
        return [_to_entity(row) for row in result.scalars()]
