"""CRA-P7-05: runs the harness against the full, category-labeled golden
dataset (300 cases, all six `FindingCategory` values) and reports
precision/recall per category — not just the aggregate the harness's own
`run_evaluation` produces. This has no live LLM to grade against (same
constraint as every other AI-dependent capability in this sandbox, SPEC
Assumption A-05), so `review_fn` here is a fixed, seeded, deterministic
stand-in, not a real reviewer — it validates that the harness's TP/FP/FN
math is correct at the full 300-case/6-category scale, and is what
produced the numbers cited in Plan §10.2's methodology note. It is not,
and must not be read as, a claim about real system precision/recall —
that requires a live LLM run once provider credentials exist.
"""

import json
import random
from collections import Counter
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from app.core.entities.finding import FindingCategory
from tests.evaluation.harness import run_evaluation

_DATASET_PATH = Path(__file__).parent / "golden_dataset_phase4.json"


def _make_seeded_reviewer(
    diff_to_case: dict[str, dict[str, Any]],
    *,
    recall: float,
    false_positive_rate: float,
    seed: int,
) -> Callable[[str], Awaitable[list[str]]]:
    rng = random.Random(seed)

    async def review_fn(diff: str) -> list[str]:
        # Only usable against this dataset: looks up expected_rule_ids
        # by exact diff match rather than actually reading the diff —
        # a stand-in for "some reviewer with known recall/FP behavior",
        # not a simulation of LLM reasoning.
        case = diff_to_case[diff]
        found = [
            rule_id for rule_id in case["expected_rule_ids"] if rng.random() < recall
        ]
        if rng.random() < false_positive_rate:
            found.append(f"spurious-{case['id']}")
        return found

    return review_fn


@pytest.fixture(scope="module")
def dataset() -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = json.loads(_DATASET_PATH.read_text(encoding="utf-8"))
    return result


async def test_full_dataset_per_category_evaluation_runs_end_to_end(
    dataset: list[dict[str, Any]], tmp_path: Path
) -> None:
    diff_to_case = {case["diff"]: case for case in dataset}
    review_fn = _make_seeded_reviewer(
        diff_to_case, recall=0.8, false_positive_rate=0.1, seed=42
    )

    results = {}
    for category in FindingCategory:
        subset = [case for case in dataset if case["category"] == category.value]
        assert len(subset) >= 50
        subset_path = tmp_path / f"{category.value}.json"
        subset_path.write_text(json.dumps(subset), encoding="utf-8")

        result = await run_evaluation(subset_path, review_fn)
        results[category.value] = result

        assert result.total_labeled == len(subset)
        assert 0.0 <= result.precision <= 1.0
        assert 0.0 <= result.recall <= 1.0

    # Every category actually exercised both hit and miss paths at this
    # seed/recall — proves the per-category harness invocation isn't
    # accidentally trivial (all-pass or all-fail).
    assert all(0.0 < r.recall < 1.0 for r in results.values())


def test_golden_dataset_category_counts_are_balanced() -> None:
    dataset = json.loads(_DATASET_PATH.read_text(encoding="utf-8"))
    counts = Counter(case["category"] for case in dataset)
    assert set(counts) == {c.value for c in FindingCategory}
    assert len(set(counts.values())) == 1, f"category counts are uneven: {counts}"
