from typing import Protocol
from uuid import UUID


class CostGuardPort(Protocol):
    def record_and_check(self, review_id: UUID, cost_usd: float) -> None:
        """Raises `CostBudgetExceededError` once cumulative spend for this
        review exceeds its ceiling (SPEC §11.3 Cost Guard). A `Protocol`
        boundary (not the concrete `CostGuard`) specifically so
        `LoggingLLMClient` — a sibling module in the same `tools` layer —
        depends on this interface instead of importing another `tools`
        submodule directly (DP-07)."""
        ...
