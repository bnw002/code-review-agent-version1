class ConfidenceScorer:
    """Weighted combination of up to three signals (SPEC §9.6, FR-AN-09):
    LLM self-reported confidence (0.4), static-analysis agreement (0.3),
    and historical acceptance rate (0.3) — all configurable. When a
    signal is unavailable (no static-analysis cross-check for this
    category, or fewer than the ≥20-sample threshold for historical data,
    FR-CORE-06), its weight is excluded and the remaining weights are
    renormalized to sum to 1 — never a crash, never a silently-wrong
    hardcoded default."""

    def __init__(
        self,
        *,
        llm_weight: float = 0.4,
        static_analysis_weight: float = 0.3,
        historical_weight: float = 0.3,
    ) -> None:
        self._llm_weight = llm_weight
        self._static_analysis_weight = static_analysis_weight
        self._historical_weight = historical_weight

    def score(
        self,
        *,
        llm_self_reported_confidence: float,
        static_analysis_agrees: bool | None = None,
        historical_acceptance_rate: float | None = None,
    ) -> float:
        components: list[tuple[float, float]] = [
            (self._llm_weight, llm_self_reported_confidence)
        ]
        if static_analysis_agrees is not None:
            components.append(
                (self._static_analysis_weight, 1.0 if static_analysis_agrees else 0.0)
            )
        if historical_acceptance_rate is not None:
            components.append((self._historical_weight, historical_acceptance_rate))

        total_weight = sum(weight for weight, _ in components)
        raw_score = sum(weight * value for weight, value in components) / total_weight
        return max(0.0, min(1.0, raw_score))
