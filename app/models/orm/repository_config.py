from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.orm.base import Base


class RepositoryConfigORM(Base):
    __tablename__ = "repository_config"
    __table_args__ = (
        UniqueConstraint(
            "repository_id", "version", name="uq_repository_config_version"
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
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    enabled_engines: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    confidence_thresholds: Mapped[dict[str, float]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    suppressions: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    custom_rules: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
