from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api import deps
from app.core.entities.feedback import FeedbackAction
from app.core.entities.user import User
from app.core.entities.user_repository_role import Role
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.feedback_repository import FeedbackRepositoryPort
from app.memory.feedback import FeedbackService
from app.models.dto.feedback import FeedbackRequest, FeedbackResponse
from app.security.rbac import require_role

router = APIRouter(prefix="/findings", tags=["findings"])


@router.post(
    "/{finding_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
@require_role(Role.REVIEWER)
async def submit_feedback(
    finding_id: UUID,
    payload: FeedbackRequest,
    repository_id: UUID = Depends(deps.resolve_repository_id_for_finding),
    current_user: User = Depends(deps.get_current_user),
    user_repository: UserRepositoryPort = Depends(deps.get_user_repository),
    audit_log: AuditLogPort = Depends(deps.get_audit_log),
    feedback_repository: FeedbackRepositoryPort = Depends(deps.get_feedback_repository),
) -> FeedbackResponse:
    feedback_service = FeedbackService(feedback_repository)
    feedback = await feedback_service.record(
        finding_id,
        current_user.id,
        FeedbackAction(payload.action),
        note=payload.note,
        edited_patch=payload.edited_patch,
    )
    return FeedbackResponse.from_entity(feedback)
