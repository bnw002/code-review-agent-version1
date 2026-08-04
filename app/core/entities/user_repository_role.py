from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    VIEWER = "viewer"
    REVIEWER = "reviewer"
    ADMIN = "admin"


# Ordering used for "does role X satisfy a minimum-role-Y requirement" checks
# (SPEC §19.3: reviewer implies viewer, admin implies reviewer+viewer).
_ROLE_RANK: dict[Role, int] = {Role.VIEWER: 0, Role.REVIEWER: 1, Role.ADMIN: 2}


def role_satisfies(actual: Role, required: Role) -> bool:
    return _ROLE_RANK[actual] >= _ROLE_RANK[required]


@dataclass(frozen=True, slots=True)
class UserRepositoryRole:
    id: UUID
    user_id: UUID
    repository_id: UUID
    role: Role
