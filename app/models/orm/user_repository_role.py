from uuid import UUID

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.entities.user_repository_role import Role
from app.models.orm.base import Base


class UserRepositoryRoleORM(Base):
    __tablename__ = "user_repository_role"
    __table_args__ = (
        UniqueConstraint("user_id", "repository_id", name="uq_user_repository_role"),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("uuid_generate_v7()"),
    )
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("user.id"), nullable=False, index=True
    )
    repository_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("repository.id"), nullable=False, index=True
    )
    role: Mapped[Role] = mapped_column(SAEnum(Role), nullable=False)
