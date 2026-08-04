from dataclasses import dataclass, field
from uuid import UUID

from app.core.entities.review_context import ReviewContext
from app.core.ports.context_builder import ContextBuilderPort
from app.tools.executor import Observation


@dataclass(slots=True)
class AgentContext:
    """Mutable per-review ReAct state — distinct from the immutable
    `ReviewContext` (which describes the review's static inputs)."""

    review_id: UUID
    diff: str
    max_steps: int = 15
    step_count: int = 0
    observations: list[Observation] = field(default_factory=list)
    final_answer: str | None = None

    def record(self, observation: Observation) -> None:
        self.observations.append(observation)
        self.step_count += 1

    @property
    def should_stop(self) -> bool:
        return self.final_answer is not None or self.step_count >= self.max_steps


class ContextBuilder(ContextBuilderPort):
    """Minimal v1 implementation (SPEC §11.3) — token-budget-aware
    trimming/prioritization is a documented future refinement; for now it
    returns the diff unchanged."""

    async def build(self, ctx: ReviewContext) -> str:
        return ctx.diff
