from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class FeedbackAction(StrEnum):
    ACCEPT = "accept"
    REJECT = "reject"
    EDIT = "edit"
    MUTE = "mute"


@dataclass(frozen=True, slots=True)
class Feedback:
    id: UUID
    finding_id: UUID
    actor_id: UUID
    action: FeedbackAction
    created_at: datetime
    note: str | None = None
    edited_patch: str | None = None
