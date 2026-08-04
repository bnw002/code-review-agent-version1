from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any, TypeVar, cast
from uuid import UUID

from app.core.entities.user import User
from app.core.entities.user_repository_role import Role
from app.core.exceptions import ForbiddenError
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort

T = TypeVar("T")


def require_role(
    role: Role,
) -> Callable[[Callable[..., Awaitable[T]]], Callable[..., Awaitable[T]]]:
    """Route decorator (SPEC §19.3). The wrapped route must `Depends()`-
    inject `current_user: User`, `repository_id: UUID`,
    `user_repository: UserRepositoryPort`, and `audit_log: AuditLogPort`
    under those exact kwarg names — this decorator reads them by name
    rather than widening every route's own signature."""

    def decorator(func: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> T:
            current_user = cast(User, kwargs["current_user"])
            repository_id = cast(UUID, kwargs["repository_id"])
            user_repository = cast(UserRepositoryPort, kwargs["user_repository"])
            audit_log = cast(AuditLogPort, kwargs["audit_log"])

            if current_user.is_platform_admin or await user_repository.user_has_role(
                current_user.id, repository_id, role
            ):
                return await func(*args, **kwargs)

            await audit_log.record(
                actor_id=current_user.id,
                event_type="rbac_denied",
                repository_id=repository_id,
                payload={"required_role": role.value},
            )
            raise ForbiddenError(
                f"requires at least '{role.value}' role on this repository"
            )

        return wrapper

    return decorator


def require_platform_admin() -> (
    Callable[[Callable[..., Awaitable[T]]], Callable[..., Awaitable[T]]]
):
    """For platform-level actions with no existing `repository_id` to
    scope against (e.g. registering a brand-new repository) — gated on
    `User.is_platform_admin` alone, not a per-repository role. The
    wrapped route must `Depends()`-inject `current_user: User` and
    `audit_log: AuditLogPort`."""

    def decorator(func: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> T:
            current_user = cast(User, kwargs["current_user"])
            audit_log = cast(AuditLogPort, kwargs["audit_log"])

            if current_user.is_platform_admin:
                return await func(*args, **kwargs)

            await audit_log.record(
                actor_id=current_user.id,
                event_type="rbac_denied",
                repository_id=None,
                payload={"required_role": "platform_admin"},
            )
            raise ForbiddenError("requires platform admin")

        return wrapper

    return decorator
