from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.feedback import Feedback, FeedbackAction
from app.core.ports.feedback_repository import FeedbackRepositoryPort
from app.models.orm.feedback import FeedbackORM
from app.models.orm.finding import FindingORM
from app.models.orm.review import ReviewORM


async def _set_tenant_scope(session: AsyncSession, repository_id: UUID) -> None:
    await session.execute(
        text("SELECT set_config('app.current_repository_id', :rid, true)"),
        {"rid": str(repository_id)},
    )


def _to_entity(row: FeedbackORM) -> Feedback:
    return Feedback(
        id=row.id,
        finding_id=row.finding_id,
        actor_id=row.actor_id,
        action=FeedbackAction(row.action),
        created_at=row.created_at,
        note=row.note,
        edited_patch=row.edited_patch,
    )


class SqlAlchemyFeedbackRepository(FeedbackRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(
        self,
        *,
        finding_id: UUID,
        actor_id: UUID,
        action: FeedbackAction,
        note: str | None = None,
        edited_patch: str | None = None,
    ) -> Feedback:
        # `feedback` has no `repository_id` column of its own (RLS scopes
        # it via a 2-hop subquery through `finding` -> `review`), so unlike
        # `SqlAlchemyReviewRepository.create` this method can't re-apply
        # the tenant GUC from a parameter it already has — it must look
        # the tenant up first, while the caller's GUC (set by
        # `get_finding_tenant_scoped_session`) is still valid for this
        # same read.
        repository_id = (
            await self._session.execute(
                select(ReviewORM.repository_id)
                .join(FindingORM, FindingORM.review_id == ReviewORM.id)
                .where(FindingORM.id == finding_id)
            )
        ).scalar_one()

        row = FeedbackORM(
            finding_id=finding_id,
            actor_id=actor_id,
            action=action,
            note=note,
            edited_patch=edited_patch,
        )
        self._session.add(row)
        await self._session.commit()
        # `commit()` ends the transaction the caller's `is_local` GUC was
        # scoped to — re-apply it (now that we know the tenant) before
        # `refresh()`'s SELECT, same fix as `SqlAlchemyReviewRepository`.
        await _set_tenant_scope(self._session, repository_id)
        await self._session.refresh(row)
        return _to_entity(row)

    async def recent_for_rule(
        self, repository_id: UUID, rule_id: str, *, limit: int = 100
    ) -> list[Feedback]:
        stmt = (
            select(FeedbackORM)
            .join(FindingORM, FeedbackORM.finding_id == FindingORM.id)
            .join(ReviewORM, FindingORM.review_id == ReviewORM.id)
            .where(
                ReviewORM.repository_id == repository_id,
                FindingORM.rule_id == rule_id,
            )
            .order_by(FeedbackORM.created_at.desc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return [_to_entity(row) for row in result.scalars()]
