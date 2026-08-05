from uuid import UUID

from app.core.entities.feedback import Feedback, FeedbackAction
from app.core.ports.feedback_repository import FeedbackRepositoryPort


class FeedbackService:
    def __init__(self, feedback_repository: FeedbackRepositoryPort) -> None:
        self._repo = feedback_repository

    async def record(
        self,
        finding_id: UUID,
        actor_id: UUID,
        action: FeedbackAction,
        *,
        note: str | None = None,
        edited_patch: str | None = None,
    ) -> Feedback:
        # Always inserts a new row, even if this finding already has
        # feedback from this actor — the audit trail (SPEC §11.3 Feedback
        # Collector) is append-only; "last write wins" describes which
        # row the Learning Pipeline treats as current, not a mutation of
        # history.
        return await self._repo.append(
            finding_id=finding_id,
            actor_id=actor_id,
            action=action,
            note=note,
            edited_patch=edited_patch,
        )
