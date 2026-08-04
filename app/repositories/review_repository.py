from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.ports.review_repository import ReviewRepositoryPort
from app.models.orm.review import ReviewORM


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
        result = await self._session.execute(
            select(ReviewORM)
            .where(ReviewORM.repository_id == repository_id)
            .order_by(ReviewORM.started_at.desc())
        )
        return [_to_entity(row) for row in result.scalars()]

    async def find_by_pr_head_sha(
        self, repository_id: UUID, pull_request_number: int, head_sha: str
    ) -> Review | None:
        result = await self._session.execute(
            select(ReviewORM).where(
                ReviewORM.repository_id == repository_id,
                ReviewORM.pull_request_number == pull_request_number,
                ReviewORM.head_sha == head_sha,
            )
        )
        row = result.scalars().first()
        return _to_entity(row) if row is not None else None
