from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.feedback import Feedback, FeedbackAction
from app.core.ports.feedback_repository import FeedbackRepositoryPort
from app.models.orm.feedback import FeedbackORM
from app.models.orm.finding import FindingORM
from app.models.orm.review import ReviewORM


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
        row = FeedbackORM(
            finding_id=finding_id,
            actor_id=actor_id,
            action=action,
            note=note,
            edited_patch=edited_patch,
        )
        self._session.add(row)
        await self._session.commit()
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
