import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class EvalResult:
    precision: float
    recall: float
    total_labeled: int


async def run_evaluation(
    dataset_path: Path,
    review_fn: Callable[[str], Awaitable[list[str]]],
) -> EvalResult:
    """Computes precision/recall by rule_id set comparison (SPEC §24.4)
    against a labeled dataset. `review_fn` takes a diff and returns the
    rule_ids of the findings a review pipeline produced for it — kept
    generic so this harness works against a real orchestrator run or a
    fake, without depending on either."""
    raw = await asyncio.to_thread(dataset_path.read_text, encoding="utf-8")
    dataset = json.loads(raw)

    true_positives = 0
    false_positives = 0
    false_negatives = 0
    total_labeled = 0

    for case in dataset:
        expected_rule_ids = set(case["expected_rule_ids"])
        total_labeled += len(expected_rule_ids)

        found_rule_ids = set(await review_fn(case["diff"]))

        true_positives += len(found_rule_ids & expected_rule_ids)
        false_positives += len(found_rule_ids - expected_rule_ids)
        false_negatives += len(expected_rule_ids - found_rule_ids)

    precision = (
        true_positives / (true_positives + false_positives)
        if (true_positives + false_positives)
        else 0.0
    )
    recall = (
        true_positives / (true_positives + false_negatives)
        if (true_positives + false_negatives)
        else 0.0
    )
    return EvalResult(precision=precision, recall=recall, total_labeled=total_labeled)
