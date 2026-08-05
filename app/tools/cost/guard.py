from uuid import UUID

from app.core.exceptions import CostBudgetExceededError


class CostGuard:
    """Tracks cumulative LLM spend per review against a ceiling (SPEC
    §11.3 Cost Guard, AI-26). One instance is shared across a review's
    lifetime (constructed per-review at the composition root, not a
    process-wide singleton) so `_spent` never mixes reviews."""

    def __init__(self, max_cost_usd_per_review: float) -> None:
        self._max_cost = max_cost_usd_per_review
        self._spent: dict[UUID, float] = {}

    def record_and_check(self, review_id: UUID, cost_usd: float) -> None:
        spent = self._spent.get(review_id, 0.0) + cost_usd
        self._spent[review_id] = spent
        if spent > self._max_cost:
            raise CostBudgetExceededError(
                f"review {review_id} exceeded ${self._max_cost:.2f} "
                f"(spent ${spent:.2f})"
            )
