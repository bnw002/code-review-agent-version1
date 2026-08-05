from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.core.entities.feedback import Feedback, FeedbackAction
from app.memory.feedback import FeedbackService


class _FakeFeedbackRepository:
    def __init__(self) -> None:
        self.appended: list[Feedback] = []

    async def append(
        self,
        *,
        finding_id: UUID,
        actor_id: UUID,
        action: FeedbackAction,
        note: str | None = None,
        edited_patch: str | None = None,
    ) -> Feedback:
        feedback = Feedback(
            id=uuid4(),
            finding_id=finding_id,
            actor_id=actor_id,
            action=action,
            created_at=datetime.now(UTC),
            note=note,
            edited_patch=edited_patch,
        )
        self.appended.append(feedback)
        return feedback

    async def recent_for_rule(
        self, repository_id: UUID, rule_id: str, *, limit: int = 100
    ) -> list[Feedback]:
        raise NotImplementedError


async def test_record_persists_with_full_audit_fields() -> None:
    repo = _FakeFeedbackRepository()
    service = FeedbackService(repo)
    finding_id, actor_id = uuid4(), uuid4()

    feedback = await service.record(
        finding_id, actor_id, FeedbackAction.REJECT, note="false positive"
    )

    assert feedback.finding_id == finding_id
    assert feedback.actor_id == actor_id
    assert feedback.action == FeedbackAction.REJECT
    assert feedback.note == "false positive"


async def test_repeated_feedback_is_last_write_wins_not_overwritten() -> None:
    repo = _FakeFeedbackRepository()
    service = FeedbackService(repo)
    finding_id, actor_id = uuid4(), uuid4()

    await service.record(finding_id, actor_id, FeedbackAction.ACCEPT)
    await service.record(finding_id, actor_id, FeedbackAction.REJECT)

    # Both events survive in the audit trail — the second insert never
    # overwrote or removed the first (SPEC §11.3 Feedback Collector).
    assert len(repo.appended) == 2
    assert [f.action for f in repo.appended] == [
        FeedbackAction.ACCEPT,
        FeedbackAction.REJECT,
    ]
