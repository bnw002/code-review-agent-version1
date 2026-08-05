from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entities.finding import (
    Finding,
    FindingCategory,
    FindingSeverity,
    FindingStatus,
)
from app.core.ports.finding_repository import FindingRepositoryPort
from app.models.orm.finding import FindingORM


def _to_entity(row: FindingORM) -> Finding:
    return Finding(
        id=row.id,
        review_id=row.review_id,
        category=FindingCategory(row.category),
        severity=FindingSeverity(row.severity),
        file_path=row.file_path,
        line_start=row.line_start,
        line_end=row.line_end,
        message=row.message,
        confidence_score=float(row.confidence),
        created_at=row.created_at,
        status=FindingStatus(row.status),
        rule_id=row.rule_id,
        suggested_patch=row.suggested_patch,
        model_id=row.model_id,
        prompt_id=row.prompt_id,
        prompt_version=row.prompt_version,
    )


class SqlAlchemyFindingRepository(FindingRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_many(self, findings: list[Finding]) -> list[Finding]:
        rows = [
            FindingORM(
                review_id=f.review_id,
                category=f.category,
                severity=f.severity,
                message=f.message,
                file_path=f.file_path,
                line_start=f.line_start,
                line_end=f.line_end,
                confidence=f.confidence_score,
                status=f.status,
                rule_id=f.rule_id,
                suggested_patch=f.suggested_patch,
                model_id=f.model_id,
                prompt_id=f.prompt_id,
                prompt_version=f.prompt_version,
            )
            for f in findings
        ]
        self._session.add_all(rows)
        await self._session.commit()
        for row in rows:
            await self._session.refresh(row)
        return [_to_entity(row) for row in rows]

    async def list_for_review(
        self,
        review_id: UUID,
        *,
        severity: str | None = None,
        category: str | None = None,
        status: str | None = None,
    ) -> list[Finding]:
        stmt = select(FindingORM).where(FindingORM.review_id == review_id)
        if severity is not None:
            stmt = stmt.where(FindingORM.severity == severity)
        if category is not None:
            stmt = stmt.where(FindingORM.category == category)
        if status is not None:
            stmt = stmt.where(FindingORM.status == status)
        result = await self._session.execute(stmt)
        return [_to_entity(row) for row in result.scalars()]

    async def count_for_reviews(self, review_ids: list[UUID]) -> dict[UUID, int]:
        if not review_ids:
            return {}
        result = await self._session.execute(
            select(FindingORM.review_id, func.count())
            .where(FindingORM.review_id.in_(review_ids))
            .group_by(FindingORM.review_id)
        )
        return {review_id: count for review_id, count in result.all()}
