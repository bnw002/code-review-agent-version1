from typing import Protocol
from uuid import UUID

from app.core.entities.feedback import Feedback, FeedbackAction


class FeedbackRepositoryPort(Protocol):
    async def append(
        self,
        *,
        finding_id: UUID,
        actor_id: UUID,
        action: FeedbackAction,
        note: str | None = None,
        edited_patch: str | None = None,
    ) -> Feedback:
        """Always inserts a new row — feedback is append-only (SPEC §11.3
        Feedback Collector: "last-write-wins with full audit trail, all
        feedback events retained, not overwritten"); "last write wins"
        describes which row `recent_for_rule` treats as the current
        signal, not a mutation of prior rows."""
        ...

    async def recent_for_rule(
        self, repository_id: UUID, rule_id: str, *, limit: int = 100
    ) -> list[Feedback]:
        """Scoped by repository_id AND rule_id (MEM-03/11) — the
        reference implementation's own `recent_for_rule(rule_id)` is
        under-scoped for a multi-tenant system; a rule_id like
        "SEC-SQL-INJECTION" is not unique to one repository."""
        ...
