from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from app.core.entities.finding import Finding, FindingCategory, FindingSeverity
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.static_analysis.layer import StaticAnalysisResult


def static_analysis_agrees(
    item: dict[str, Any], results: list[StaticAnalysisResult] | None
) -> bool | None:
    """v1 heuristic: agreement means a ran analyzer's raw output mentions
    this finding's rule_id or file path. No signal at all (analyzers
    skipped/missing) yields None — "unavailable", not "disagrees" —
    matching FR-AN-09's renormalization rule."""
    if not results:
        return None
    ran_results = [r for r in results if r.ran]
    if not ran_results:
        return None

    rule_id = item.get("rule_id")
    file_path = item.get("file_path", "")
    for result in ran_results:
        if rule_id and rule_id in result.output:
            return True
        if file_path and file_path in result.output:
            return True
    return False


def build_findings(
    raw_items: list[dict[str, Any]],
    *,
    review_id: UUID,
    category: FindingCategory,
    confidence_scorer: ConfidenceScorer,
    static_analysis_results: list[StaticAnalysisResult] | None = None,
) -> list[Finding]:
    findings = []
    for item in raw_items:
        agrees = static_analysis_agrees(item, static_analysis_results)
        confidence = confidence_scorer.score(
            llm_self_reported_confidence=float(item.get("self_confidence", 0.5)),
            static_analysis_agrees=agrees,
        )
        findings.append(
            Finding(
                id=uuid4(),
                review_id=review_id,
                category=category,
                severity=FindingSeverity(item["severity"]),
                file_path=item["file_path"],
                line_start=int(item["line_start"]),
                line_end=int(item["line_end"]),
                message=item["message"],
                confidence_score=confidence,
                created_at=datetime.now(UTC),
                rule_id=item.get("rule_id"),
                suggested_patch=item.get("suggested_patch"),
            )
        )
    return findings
