import json
from collections import Counter
from pathlib import Path

import pytest

from app.core.entities.finding import FindingCategory
from tests.evaluation.harness import run_evaluation

_DATASET_PATH = Path(__file__).parent / "golden_dataset_phase4.json"
_MIN_EXAMPLES_PER_CATEGORY = 50


@pytest.fixture
def tiny_dataset(tmp_path: Path) -> Path:
    # A small, fixed-content dataset owned by this test alone — the real
    # golden_dataset_phase4.json grows independently (CRA-P7-02), so the
    # harness's own TP/FP/FN math must not be coupled to its evolving
    # content.
    cases = [
        {
            "id": "hardcoded-aws-key",
            "diff": '+ AWS_SECRET_KEY = "AKIA..."',
            "expected_rule_ids": ["hardcoded-secret"],
        },
        {
            "id": "sql-injection-example",
            "diff": '+ cursor.execute(f"SELECT * FROM users WHERE id={id}")',
            "expected_rule_ids": ["sql-injection"],
        },
        {
            "id": "n-plus-one-example",
            "diff": (
                "+ order.details = "
                "Detail.query.filter_by(id=order.customer_id).first()"
            ),
            "expected_rule_ids": ["n-plus-one-query"],
        },
        {
            "id": "missing-docstring-example",
            "diff": (
                "+ def calculate_shipping_cost(order):\n"
                "+     return order.weight * 0.5"
            ),
            "expected_rule_ids": ["missing-docstring"],
        },
    ]
    path = tmp_path / "tiny_dataset.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    return path


async def test_harness_computes_precision_and_recall_by_rule_id_set(
    tiny_dataset: Path,
) -> None:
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

    result = await run_evaluation(tiny_dataset, fake_review)

    # True positives: hardcoded-secret, n-plus-one-query, missing-docstring = 3
    # False positives: extra-false-positive = 1
    # False negatives: sql-injection = 1
    assert result.total_labeled == 4
    assert result.precision == 3 / 4
    assert result.recall == 3 / 4


def test_golden_dataset_is_well_formed() -> None:
    dataset = json.loads(_DATASET_PATH.read_text(encoding="utf-8"))
    assert 50 <= len(dataset) <= 300
    for case in dataset:
        assert "diff" in case
        assert "expected_rule_ids" in case
        assert isinstance(case["expected_rule_ids"], list)
        assert len(case["expected_rule_ids"]) >= 1
        assert "category" in case


def test_golden_dataset_covers_every_v1_finding_category_with_min_examples() -> None:
    """CRA-P7-02's acceptance check: every v1 `FindingCategory` must have
    >=50 labeled examples in the golden dataset."""
    dataset = json.loads(_DATASET_PATH.read_text(encoding="utf-8"))
    counts = Counter(case["category"] for case in dataset)

    for category in FindingCategory:
        assert counts[category.value] >= _MIN_EXAMPLES_PER_CATEGORY, (
            f"{category.value} has only {counts[category.value]} labeled "
            f"examples, need >= {_MIN_EXAMPLES_PER_CATEGORY}"
        )
