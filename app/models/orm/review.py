from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.entities.review import ReviewStatus, ReviewTargetType
from app.models.orm.base import Base


class ReviewORM(Base):
    __tablename__ = "review"
    __table_args__ = (
        Index("ix_review_repository_started_at", "repository_id", "started_at"),
        Index(
            "ix_review_repository_pr_head_sha",
            "repository_id",
            "pull_request_number",
            "head_sha",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("uuid_generate_v7()"),
    )
    repository_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("repository.id"), nullable=False, index=True
    )
    requested_by: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("user.id"), nullable=False
    )
    target_type: Mapped[ReviewTargetType] = mapped_column(
        SAEnum(ReviewTargetType), nullable=False
    )
    status: Mapped[ReviewStatus] = mapped_column(
        SAEnum(ReviewStatus), nullable=False, default=ReviewStatus.QUEUED, index=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    pull_request_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    head_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    incremental: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    prompt_snapshot_version: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    memory_snapshot_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cost_usd: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False, default=0)

    __mapper_args__ = {"eager_defaults": True}
