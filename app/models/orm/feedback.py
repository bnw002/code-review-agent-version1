from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Text, func, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.entities.feedback import FeedbackAction
from app.models.orm.base import Base


class FeedbackORM(Base):
    __tablename__ = "feedback"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("uuid_generate_v7()"),
    )
    # RESTRICT, not CASCADE: feedback history must never be silently deleted
    # by deleting the finding it's attached to (STD §9 Constraints — a
    # deliberate negative-test target, not an oversight).
    finding_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("finding.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    actor_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("user.id"), nullable=False, index=True
    )
    action: Mapped[FeedbackAction] = mapped_column(
        SAEnum(FeedbackAction), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    edited_patch: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
