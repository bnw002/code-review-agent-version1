import json
from pathlib import Path

from tests.evaluation.harness import run_evaluation

_DATASET_PATH = Path(__file__).parent / "golden_dataset_phase4.json"


async def test_harness_computes_precision_and_recall_by_rule_id_set() -> None:
    # Deterministic fake review function exercising the harness's own
    # TP/FP/FN math — not a real LLM call, since CI has no live provider
    # credentials (SPEC Assumption A-05 test design, per TEST-02).
    async def fake_review(diff: str) -> list[str]:
        if "AWS_SECRET_KEY" in diff:
            return ["hardcoded-secret", "extra-false-positive"]
        if "SELECT * FROM users" in diff:
            return []  # false negative
        if "filter_by(id=order.customer_id)" in diff:
            return ["n-plus-one-query"]
        if "calculate_shipping_cost" in diff:
            return ["missing-docstring"]
        return []

    result = await run_evaluation(_DATASET_PATH, fake_review)

    # True positives: hardcoded-secret, n-plus-one-query, missing-docstring = 3
    # False positives: extra-false-positive = 1
    # False negatives: sql-injection = 1
    assert result.total_labeled == 4  # 1+1+1+1+0 across the 5 fixtures
    assert result.precision == 3 / 4
    assert result.recall == 3 / 4


def test_golden_dataset_is_well_formed() -> None:
    """CRA-P4-09's literal target is >=30 labeled Python PRs; this
    dataset intentionally has only 5 synthetic fixtures for now — enough
    to prove the harness mechanics work end-to-end, not a claim of real
    coverage. Expanding to the full target is explicitly Plan CRA-P7-02's
    job (Phase 7), seeded from whatever this baseline grows to. Recording
    that gap here, in an assertion, rather than leaving it as an implicit
    or easily-forgotten TODO."""
    dataset = json.loads(_DATASET_PATH.read_text(encoding="utf-8"))
    assert len(dataset) == 5, (
        "golden_dataset_phase4.json has grown or shrunk — if it now has "
        ">=30 real labeled PRs, delete this test; if not, update the count"
    )
    for case in dataset:
        assert "diff" in case
        assert "expected_rule_ids" in case
        assert isinstance(case["expected_rule_ids"], list)
