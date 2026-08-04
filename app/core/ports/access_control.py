from typing import Protocol
from uuid import UUID

from app.core.entities.user import User
from app.core.entities.user_repository_role import Role


class UserRepositoryPort(Protocol):
    async def user_has_role(
        self, user_id: UUID, repository_id: UUID, role: Role
    ) -> bool: ...

    async def user_is_platform_admin(self, user_id: UUID) -> bool: ...

    async def get_or_create_by_sso_subject(
        self, *, sso_subject: str, email: str, display_name: str
    ) -> User:
        """Identity comes from a verified OIDC JWT (SPEC §19.9); a first-time
        login auto-provisions a `user` row with no elevated permissions —
        `is_platform_admin`/per-repository roles are granted separately by an
        admin (SPEC §19.3), never inferred from the token itself."""
        ...
