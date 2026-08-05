"""Evaluation-harness CLI entrypoint (SPEC §24.5, Plan CRA-P7-02/`evaluation.yml`).

Runs every finding-producing review engine this codebase actually has
against the golden dataset, per category, and reports precision/recall
against Plan §10.2's thresholds and (if a baseline exists) SPEC §24.5's
5-percentage-point regression tolerance.

Scope note: `code_smell` and `duplication` are two of the golden
dataset's six labeled categories (`CRA-P7-02`) but have no
single-diff-in/findings-out engine in this codebase to evaluate —
`DuplicationDetector` operates on a whole file set, not one diff at a
time, and no dedicated code-smell engine was ever built. Both are
reported as "not evaluated," not silently skipped or faked, so this
script's report is honest about what it actually measured. Building
those engines is a product-feature gap, not something this CI-tooling
script should paper over.

Usage:
    uv run python scripts/run_evaluation.py [--dataset PATH] [--baseline PATH]
        [--output PATH] [--update-baseline]

Exit code is non-zero if any evaluated category misses its Plan §10.2
threshold, or regresses beyond the 5-percentage-point tolerance against
the stored baseline — the signal `evaluation.yml` uses to fail the job.
"""

import argparse
import asyncio
import json
import sys
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config.settings import get_settings
from app.core.entities.finding import FindingCategory
from app.core.entities.review_context import ReviewContext
from app.prompts.manager import PromptManager
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.llm.openai_compatible_client import OpenAICompatibleClient
from app.tools.review_engines.documentation import DocumentationReviewEngine
from app.tools.review_engines.performance import PerformanceReviewEngine
from app.tools.review_engines.refactoring import RefactoringEngine
from app.tools.review_engines.security import SecurityReviewEngine
from app.tools.static_analysis.layer import StaticAnalysisLayer
from tests.evaluation.harness import EvalResult, run_evaluation

_REPO_ROOT = Path(__file__).parent.parent
_LIBRARY_DIR = _REPO_ROOT / "app" / "prompts" / "library"
_DEFAULT_DATASET = _REPO_ROOT / "tests" / "evaluation" / "golden_dataset_phase4.json"
_DEFAULT_BASELINE = _REPO_ROOT / "tests" / "evaluation" / "baseline.json"

# Plan §10.2 — the last row (refactoring) is this codebase's addition to
# the Plan's original 4-row table (SPEC's own `FindingCategory` enum has
# six values, not four); "code smell / duplication" in that table maps
# to `code_smell` here for the categories that do have engines.
_THRESHOLDS: dict[str, tuple[float, float]] = {
    "security": (0.80, 0.65),
    "performance": (0.70, 0.55),
    "documentation": (0.65, 0.50),
    "refactoring": (0.65, 0.50),
}
_REGRESSION_TOLERANCE_PCT = 5.0
_UNEVALUATED_CATEGORIES = {
    FindingCategory.CODE_SMELL.value,
    FindingCategory.DUPLICATION.value,
}


def _build_engines() -> dict[str, object]:
    settings = get_settings()
    llm = OpenAICompatibleClient(
        base_url=settings.llm.provider_base_url,
        api_key=settings.llm.api_key.get_secret_value(),
        primary_model=settings.llm.primary_model,
        fallback_model=settings.llm.fallback_model,
        pricing_usd_per_1k_tokens={
            settings.llm.primary_model: (0.0, 0.0),
            settings.llm.fallback_model: (0.0, 0.0),
        },
    )
    prompts = PromptManager(_LIBRARY_DIR)
    confidence_scorer = ConfidenceScorer()
    static_analysis = StaticAnalysisLayer()
    return {
        FindingCategory.SECURITY.value: SecurityReviewEngine(
            llm, prompts, static_analysis, confidence_scorer
        ),
        FindingCategory.PERFORMANCE.value: PerformanceReviewEngine(
            llm, prompts, confidence_scorer
        ),
        FindingCategory.DOCUMENTATION.value: DocumentationReviewEngine(
            llm, prompts, confidence_scorer
        ),
        FindingCategory.REFACTORING.value: RefactoringEngine(
            llm, prompts, confidence_scorer
        ),
    }


def _make_review_fn(
    engine: object, diff_to_case: dict[str, dict[str, Any]]
) -> Callable[[str], Awaitable[list[str]]]:
    async def review_fn(diff: str) -> list[str]:
        case = diff_to_case[diff]
        ctx = ReviewContext(
            review_id=uuid4(),
            repository_id=uuid4(),
            diff=diff,
            target_path=".",
        )
        try:
            findings = await engine.analyze(ctx)  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001
            # A single engine failing must not abort the whole
            # evaluation run (same resilience principle as
            # ReviewOrchestrator.run_review) — most likely cause in an
            # environment with no live LLM credentials is exactly that:
            # no network/auth, not a bug in the case itself.
            print(f"  [warn] {case['id']}: engine raised {exc!r}", file=sys.stderr)
            return []
        return [f.rule_id for f in findings if f.rule_id]

    return review_fn


async def _evaluate_category(
    category: str,
    dataset: list[dict[str, Any]],
    engines: dict[str, object],
    tmp_dir: Path,
) -> EvalResult | None:
    engine = engines.get(category)
    if engine is None:
        return None
    subset = [case for case in dataset if case["category"] == category]
    diff_to_case = {case["diff"]: case for case in subset}
    subset_path = tmp_dir / f"{category}.json"
    subset_path.write_text(json.dumps(subset), encoding="utf-8")
    return await run_evaluation(subset_path, _make_review_fn(engine, diff_to_case))


def _check_regression(
    category: str, result: EvalResult, baseline: dict[str, dict[str, float]]
) -> str | None:
    prior = baseline.get(category)
    if prior is None:
        return None
    for metric, value in (("precision", result.precision), ("recall", result.recall)):
        prior_value = prior.get(metric)
        if not prior_value:
            continue
        drop_pct = (prior_value - value) / prior_value * 100
        if drop_pct > _REGRESSION_TOLERANCE_PCT:
            return (
                f"{category}.{metric} regressed {drop_pct:.1f}% "
                f"(baseline {prior_value:.2f} -> {value:.2f}), "
                f"exceeds {_REGRESSION_TOLERANCE_PCT}% tolerance"
            )
    return None


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=_DEFAULT_DATASET)
    parser.add_argument("--baseline", type=Path, default=_DEFAULT_BASELINE)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--update-baseline", action="store_true")
    args = parser.parse_args(argv)

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    baseline = (
        json.loads(args.baseline.read_text(encoding="utf-8"))
        if args.baseline.exists()
        else {}
    )
    engines = _build_engines()

    failures: list[str] = []
    report: dict[str, dict[str, float | str]] = {}

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for category in FindingCategory:
            cat_value = category.value
            if cat_value in _UNEVALUATED_CATEGORIES:
                report[cat_value] = {"status": "not evaluated (no engine)"}
                print(f"{cat_value:15s} not evaluated — no single-diff engine exists")
                continue

            result = await _evaluate_category(cat_value, dataset, engines, tmp_path)
            assert result is not None
            report[cat_value] = {
                "precision": result.precision,
                "recall": result.recall,
                "total_labeled": result.total_labeled,
            }
            print(
                f"{cat_value:15s} n={result.total_labeled:3d}  "
                f"precision={result.precision:.2f}  recall={result.recall:.2f}"
            )

            precision_floor, recall_floor = _THRESHOLDS[cat_value]
            if result.precision < precision_floor:
                failures.append(
                    f"{cat_value}.precision {result.precision:.2f} < "
                    f"floor {precision_floor:.2f}"
                )
            if result.recall < recall_floor:
                failures.append(
                    f"{cat_value}.recall {result.recall:.2f} < floor {recall_floor:.2f}"
                )

            regression = _check_regression(cat_value, result, baseline)
            if regression:
                failures.append(regression)

    if args.output:
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.update_baseline:
        args.baseline.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if failures:
        print("\nFAILURES:")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    print("\nAll evaluated categories meet Plan §10.2 thresholds.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
