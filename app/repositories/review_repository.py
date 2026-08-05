from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.ports.review_repository import ReviewRepositoryPort
from app.models.orm.review import ReviewORM


async def _set_tenant_scope(session: AsyncSession, repository_id: UUID) -> None:
    # Every RLS'd table's policy now tolerates a never-set GUC (degrading
    # to "sees nothing" rather than crashing, migration 603c5d294a45), but
    # a query that ought to see its own tenant's rows still needs the GUC
    # actually set to succeed — self-scoping here, from a `repository_id`
    # this method already has, means correctness doesn't depend on the
    # caller's session having been opened via `get_tenant_scoped_session`.
    await session.execute(
        text("SELECT set_config('app.current_repository_id', :rid, true)"),
        {"rid": str(repository_id)},
    )


def _to_entity(row: ReviewORM) -> Review:
    return Review(
        id=row.id,
        repository_id=row.repository_id,
        requested_by=row.requested_by,
        target_type=ReviewTargetType(row.target_type),
        status=ReviewStatus(row.status),
        started_at=row.started_at,
        pull_request_number=row.pull_request_number,
        branch=row.branch,
        head_sha=row.head_sha,
        incremental=row.incremental,
        prompt_snapshot_version=row.prompt_snapshot_version,
        memory_snapshot_ref=row.memory_snapshot_ref,
        completed_at=row.completed_at,
        cost_usd=float(row.cost_usd),
    )


class SqlAlchemyReviewRepository(ReviewRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, review: Review) -> Review:
        await _set_tenant_scope(self._session, review.repository_id)
        row = ReviewORM(
            repository_id=review.repository_id,
            requested_by=review.requested_by,
            target_type=review.target_type,
            status=review.status,
            started_at=review.started_at,
            pull_request_number=review.pull_request_number,
            branch=review.branch,
            head_sha=review.head_sha,
            incremental=review.incremental,
            prompt_snapshot_version=review.prompt_snapshot_version,
            memory_snapshot_ref=review.memory_snapshot_ref,
            cost_usd=review.cost_usd,
        )
        self._session.add(row)
        await self._session.commit()
        # `set_config(..., true)` above is transaction-local — `commit()`
        # ends that transaction, so the GUC is gone by the time `refresh()`
        # issues its SELECT in a new one. Found by actually POSTing a real
        # webhook through the real non-superuser `app_dsn` connection
        # (Epic P7 load test), where the lenient RLS policy (migration
        # 603c5d294a45) silently hid the just-inserted row instead of
        # crashing, and `refresh()` raised `InvalidRequestError`.
        await _set_tenant_scope(self._session, review.repository_id)
        await self._session.refresh(row)
        return _to_entity(row)

    async def get(self, review_id: UUID) -> Review | None:
        row = await self._session.get(ReviewORM, review_id)
        return _to_entity(row) if row is not None else None

    async def update_status(self, review_id: UUID, status: ReviewStatus) -> None:
        row = await self._session.get(ReviewORM, review_id)
        if row is None:
            return
        row.status = status
        await self._session.commit()

    async def list_for_repository(self, repository_id: UUID) -> list[Review]:
        await _set_tenant_scope(self._session, repository_id)
        result = await self._session.execute(
            select(ReviewORM)
            .where(ReviewORM.repository_id == repository_id)
            .order_by(ReviewORM.started_at.desc())
        )
        return [_to_entity(row) for row in result.scalars()]

    async def find_by_pr_head_sha(
        self, repository_id: UUID, pull_request_number: int, head_sha: str
    ) -> Review | None:
        await _set_tenant_scope(self._session, repository_id)
        result = await self._session.execute(
            select(ReviewORM).where(
                ReviewORM.repository_id == repository_id,
                ReviewORM.pull_request_number == pull_request_number,
                ReviewORM.head_sha == head_sha,
            )
        )
        row = result.scalars().first()
        return _to_entity(row) if row is not None else None

    async def list_filtered(
        self,
        repository_id: UUID,
        *,
        branch: str | None = None,
        status: str | None = None,
        started_from: datetime | None = None,
        started_to: datetime | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[Review], int]:
        await _set_tenant_scope(self._session, repository_id)
        filters = [ReviewORM.repository_id == repository_id]
        if branch is not None:
            filters.append(ReviewORM.branch == branch)
        if status is not None:
            filters.append(ReviewORM.status == status)
        if started_from is not None:
            filters.append(ReviewORM.started_at >= started_from)
        if started_to is not None:
            filters.append(ReviewORM.started_at <= started_to)

        total = (
            await self._session.execute(
                select(func.count()).select_from(ReviewORM).where(*filters)
            )
        ).scalar_one()
        result = await self._session.execute(
            select(ReviewORM)
            .where(*filters)
            .order_by(ReviewORM.started_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return [_to_entity(row) for row in result.scalars()], total
