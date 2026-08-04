from app.tools.confidence.scorer import ConfidenceScorer


def test_all_three_signals_present() -> None:
    scorer = ConfidenceScorer()
    score = scorer.score(
        llm_self_reported_confidence=0.8,
        static_analysis_agrees=True,
        historical_acceptance_rate=0.6,
    )
    # 0.4*0.8 + 0.3*1.0 + 0.3*0.6 = 0.32 + 0.3 + 0.18 = 0.8
    assert round(score, 6) == 0.8


def test_static_analysis_disagrees_lowers_score() -> None:
    scorer = ConfidenceScorer()
    score = scorer.score(
        llm_self_reported_confidence=0.8,
        static_analysis_agrees=False,
        historical_acceptance_rate=0.6,
    )
    # 0.4*0.8 + 0.3*0.0 + 0.3*0.6 = 0.32 + 0 + 0.18 = 0.5
    assert round(score, 6) == 0.5


def test_no_historical_data_renormalizes_across_remaining_two_signals() -> None:
    scorer = ConfidenceScorer()
    score = scorer.score(
        llm_self_reported_confidence=0.8,
        static_analysis_agrees=True,
        historical_acceptance_rate=None,
    )
    # Renormalized: (0.4*0.8 + 0.3*1.0) / (0.4+0.3) = 0.62 / 0.7
    assert round(score, 6) == round(0.62 / 0.7, 6)


def test_llm_only_renormalizes_to_full_weight() -> None:
    scorer = ConfidenceScorer()
    score = scorer.score(
        llm_self_reported_confidence=0.8,
        static_analysis_agrees=None,
        historical_acceptance_rate=None,
    )
    assert round(score, 6) == 0.8


def test_score_is_clamped_to_unit_interval() -> None:
    scorer = ConfidenceScorer()
    assert scorer.score(llm_self_reported_confidence=1.5) == 1.0
    assert scorer.score(llm_self_reported_confidence=-0.5) == 0.0
