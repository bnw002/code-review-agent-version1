from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.feedback import FeedbackAction
from app.core.ports.stats_service import StatsServicePort
from app.models.orm.feedback import FeedbackORM
from app.models.orm.finding import FindingORM
from app.models.orm.review import ReviewORM


class StatsService(StatsServicePort):
    """Backs UI-06/07's finding-count/acceptance-rate view (SPEC §15.4
    `GET /repositories/{id}/stats`) — a thin read-model computed on
    request, not a materialized-aggregate table (SPEC §16.8 only names
    monthly rollups for archival, not a live-stats table)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def compute(self, repository_id: UUID, *, window_days: int) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=window_days)

        by_category_result = await self._session.execute(
            select(FindingORM.category, func.count())
            .join(ReviewORM, FindingORM.review_id == ReviewORM.id)
            .where(
                ReviewORM.repository_id == repository_id,
                FindingORM.created_at >= since,
            )
            .group_by(FindingORM.category)
        )
        findings_by_category = {
            category.value: count for category, count in by_category_result.all()
        }

        accept_reject_result = await self._session.execute(
            select(FeedbackORM.action, func.count())
            .join(FindingORM, FeedbackORM.finding_id == FindingORM.id)
            .join(ReviewORM, FindingORM.review_id == ReviewORM.id)
            .where(
                ReviewORM.repository_id == repository_id,
                FeedbackORM.action.in_([FeedbackAction.ACCEPT, FeedbackAction.REJECT]),
            )
            .group_by(FeedbackORM.action)
        )
        counts = {action.value: count for action, count in accept_reject_result.all()}
        accepted, rejected = counts.get("accept", 0), counts.get("reject", 0)
        total_judged = accepted + rejected
        acceptance_rate = accepted / total_judged if total_judged else None

        return {
            "findings_by_category": findings_by_category,
            "acceptance_rate": acceptance_rate,
            "window_days": window_days,
        }
