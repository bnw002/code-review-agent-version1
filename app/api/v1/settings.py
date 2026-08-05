from fastapi import APIRouter, Depends

from app.api import deps
from app.config.settings import get_settings
from app.core.entities.user import User
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.settings_repository import SettingsRepositoryPort
from app.models.dto.settings import GlobalSettingsRequest, GlobalSettingsResponse
from app.security.rbac import require_platform_admin

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=GlobalSettingsResponse)
async def get_global_settings(
    settings_repository: SettingsRepositoryPort = Depends(deps.get_settings_repository),
    current_user: User = Depends(deps.get_current_user),
) -> GlobalSettingsResponse:
    stored = await settings_repository.get_global()
    return GlobalSettingsResponse.from_stored(
        stored,
        default_llm_model=get_settings().llm.primary_model,
        github_app_configured=bool(get_settings().github.app_id),
    )


@router.put("", response_model=GlobalSettingsResponse)
@require_platform_admin()
async def update_global_settings(
    payload: GlobalSettingsRequest,
    settings_repository: SettingsRepositoryPort = Depends(deps.get_settings_repository),
    current_user: User = Depends(deps.get_current_user),
    audit_log: AuditLogPort = Depends(deps.get_audit_log),
) -> GlobalSettingsResponse:
    # `require_platform_admin`, not `require_role`: global settings have
    # no `repository_id` to scope a per-repository role check against —
    # the same reasoning `POST /repositories` already applies (SPEC
    # §19.3's per-repository RBAC model has nothing to say about a
    # platform-wide resource).
    await settings_repository.set_global(payload.model_dump(exclude_none=True))
    stored = await settings_repository.get_global()
    return GlobalSettingsResponse.from_stored(
        stored,
        default_llm_model=get_settings().llm.primary_model,
        github_app_configured=bool(get_settings().github.app_id),
    )
