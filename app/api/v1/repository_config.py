from uuid import UUID

from fastapi import APIRouter, Depends

from app.api import deps
from app.core.entities.user import User
from app.core.entities.user_repository_role import Role
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.repository_config_repository import RepositoryConfigRepositoryPort
from app.models.dto.repository_config import (
    RepositoryConfigRequest,
    RepositoryConfigResponse,
)
from app.security.rbac import require_role

router = APIRouter(prefix="/repositories", tags=["repository-config"])

_EMPTY_CONFIG = RepositoryConfigResponse(
    enabled_engines=[], confidence_thresholds={}, suppressions=[], custom_rules=[]
)


@router.get("/{repository_id}/config", response_model=RepositoryConfigResponse)
async def get_config(
    repository_id: UUID,
    config_repository: RepositoryConfigRepositoryPort = Depends(
        deps.get_repository_config_repository
    ),
    current_user: User = Depends(deps.get_current_user),  # any authenticated grant
) -> RepositoryConfigResponse:
    config = await config_repository.get(repository_id)
    # No config row yet is not a 404 — an unconfigured repository simply
    # has every setting at its empty/global default (SPEC §11.3 Rule
    # Engine recovery strategy: a missing/malformed config falls back to
    # defaults, never a hard error).
    return (
        _EMPTY_CONFIG
        if config is None
        else RepositoryConfigResponse.from_entity(config)
    )


@router.put("/{repository_id}/config", response_model=RepositoryConfigResponse)
@require_role(Role.ADMIN)
async def update_config(
    repository_id: UUID,
    payload: RepositoryConfigRequest,
    config_repository: RepositoryConfigRepositoryPort = Depends(
        deps.get_repository_config_repository
    ),
    current_user: User = Depends(deps.get_current_user),
    user_repository: UserRepositoryPort = Depends(deps.get_user_repository),
    audit_log: AuditLogPort = Depends(deps.get_audit_log),
) -> RepositoryConfigResponse:
    if payload.suppressions is not None:
        await config_repository.set_suppressions(repository_id, payload.suppressions)
    if payload.custom_rules is not None:
        await config_repository.set_custom_rules(repository_id, payload.custom_rules)
    if payload.enabled_engines is not None:
        await config_repository.set_enabled_engines(
            repository_id, payload.enabled_engines
        )
    if payload.confidence_thresholds is not None:
        await config_repository.set_confidence_thresholds(
            repository_id, payload.confidence_thresholds
        )

    config = await config_repository.get(
        repository_id
    )  # SPEC §15.4: echoes stored config
    return (
        _EMPTY_CONFIG
        if config is None
        else RepositoryConfigResponse.from_entity(config)
    )
