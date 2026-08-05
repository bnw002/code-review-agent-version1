from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.core.entities.feedback import Feedback


class FeedbackRequest(BaseModel):
    action: Literal["accept", "reject", "edit", "mute"]
    note: str | None = None
    edited_patch: str | None = None


class FeedbackResponse(BaseModel):
    feedback_id: UUID
    finding_id: UUID
    action: str
    recorded_at: datetime

    @classmethod
    def from_entity(cls, feedback: Feedback) -> "FeedbackResponse":
        return cls(
            feedback_id=feedback.id,
            finding_id=feedback.finding_id,
            action=feedback.action.value,
            recorded_at=feedback.created_at,
        )
