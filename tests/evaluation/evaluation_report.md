# Evaluation Report — Epic P7 (`CRA-P7-05`)

## What this is, and what it is not

This is **not** a measurement of the Code Review Agent's real precision
or recall. This sandbox has no live LLM provider credentials — the same
constraint noted for every AI-dependent capability since Epic P4 (SPEC
Assumption A-05) — so there is no way to run the actual review engines
against the golden dataset and grade their output here. A genuine
evaluation run requires live credentials and has to happen before
Plan §10.2's thresholds can be marked "met" rather than merely
"recorded."

What this report **does** verify: that `tests/evaluation/harness.py`'s
precision/recall math (`run_evaluation`) is correct and scales cleanly
to the full golden dataset produced by `CRA-P7-02` — 300 labeled cases,
50 per `FindingCategory`, across all 6 v1 categories — broken down
per-category rather than only in aggregate. That's a genuine,
executable test of the harness itself
(`tests/evaluation/test_full_dataset_evaluation.py`), just not of the
LLM-driven review pipeline.

## Method

`review_fn` is a seeded, deterministic stand-in (not a real reviewer):
for each case it independently keeps each of the case's
`expected_rule_ids` with probability 0.8 (simulated recall) and adds one
spurious extra finding with probability 0.1 (simulated false-positive
rate), using `random.Random(42)` for reproducibility. This produces
non-trivial, varied TP/FP/FN counts per case without claiming to model
how an LLM actually reasons about a diff.

## Results (mechanics validation, not a quality claim)

| Category | n | Precision | Recall |
|---|---|---|---|
| security | 50 | 0.81 | 0.70 |
| performance | 50 | 0.91 | 0.78 |
| documentation | 50 | 0.91 | 0.80 |
| code_smell | 50 | 0.97 | 0.70 |
| duplication | 50 | 0.86 | 0.86 |
| refactoring | 50 | 0.87 | 0.82 |

All six categories: `n == 50` (matches `CRA-P7-02`'s acceptance check),
precision and recall both strictly between 0 and 1 (the harness
correctly counted a genuine mix of true/false positives/negatives in
every category, not a degenerate all-pass or all-fail run).

## Where the real thresholds came from instead

Plan §10.2's precision/recall floors were set as a documented judgment
call (Tech Lead role, this dev-process session) informed by general
code-review-tooling UX practice — precision above recall in every
category (false positives erode user trust faster than occasional
misses), Security held to the highest bar on both axes — not derived
from the numbers in this report. See Plan §10.2 for the full table and
rationale.

## Next step before go-live

Re-run the harness with a real `review_fn` backed by the live
orchestrator (`app/agents/orchestrator.py` + real LLM credentials)
against this same 300-case dataset, and confirm each category's actual
precision/recall meets Plan §10.2's floor before Phase 8 sign-off
(Plan §10.1).