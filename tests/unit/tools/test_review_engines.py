import json
from pathlib import Path
from uuid import uuid4

from app.core.entities.finding import FindingCategory
from app.core.entities.review_context import ReviewContext
from app.core.ports.llm_client import LLMClientPort, LLMResponse
from app.prompts.manager import PromptManager
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.review_engines.documentation import DocumentationReviewEngine
from app.tools.review_engines.generic_llm import GenericLLMReviewEngine
from app.tools.review_engines.performance import PerformanceReviewEngine
from app.tools.review_engines.security import SecurityReviewEngine
from app.tools.static_analysis.layer import StaticAnalysisLayer

_LIBRARY_DIR = (
    Path(__file__).parent.parent.parent.parent / "app" / "prompts" / "library"
)

_ONE_FINDING = [
    {
        "file_path": "app/foo.py",
        "line_start": 1,
        "line_end": 2,
        "severity": "high",
        "message": "a problem",
        "self_confidence": 0.9,
        "rule_id": "some-rule",
    }
]


class _FakeLLMClient(LLMClientPort):
    def __init__(self, content: str) -> None:
        self._content = content
        self.calls: list[str] = []

    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        self.calls.append(system)
        return LLMResponse(
            content=self._content,
            model="fake",
            input_tokens=1,
            output_tokens=1,
            cost_usd=0.0,
        )


def _ctx() -> ReviewContext:
    return ReviewContext(
        review_id=uuid4(), repository_id=uuid4(), diff="+ x = 1", target_path="."
    )


async def test_security_engine_produces_findings_matching_protocol() -> None:
    llm = _FakeLLMClient(json.dumps(_ONE_FINDING))
    engine = SecurityReviewEngine(
        llm, PromptManager(_LIBRARY_DIR), StaticAnalysisLayer(), ConfidenceScorer()
    )

    findings = await engine.analyze(_ctx())

    assert engine.engine_id == "security"
    assert len(findings) == 1
    assert findings[0].category == FindingCategory.SECURITY
    assert findings[0].file_path == "app/foo.py"
    assert 0.0 <= findings[0].confidence_score <= 1.0


async def test_performance_engine_produces_findings() -> None:
    llm = _FakeLLMClient(json.dumps(_ONE_FINDING))
    engine = PerformanceReviewEngine(
        llm, PromptManager(_LIBRARY_DIR), ConfidenceScorer()
    )

    findings = await engine.analyze(_ctx())

    assert engine.engine_id == "performance"
    assert findings[0].category == FindingCategory.PERFORMANCE


async def test_documentation_engine_produces_findings() -> None:
    llm = _FakeLLMClient(json.dumps(_ONE_FINDING))
    engine = DocumentationReviewEngine(
        llm, PromptManager(_LIBRARY_DIR), ConfidenceScorer()
    )

    findings = await engine.analyze(_ctx())

    assert engine.engine_id == "documentation"
    assert findings[0].category == FindingCategory.DOCUMENTATION


async def test_generic_llm_engine_runs_all_three_templates_and_merges_findings() -> (
    None
):
    """The exact bug the reference project's own history records: a first
    draft of this engine silently ran only the security template despite
    claiming to be general-purpose. This test would catch that class of
    regression directly."""
    llm = _FakeLLMClient(json.dumps(_ONE_FINDING))
    engine = GenericLLMReviewEngine(
        llm, PromptManager(_LIBRARY_DIR), ConfidenceScorer()
    )

    findings = await engine.analyze(_ctx())

    assert engine.engine_id == "generic_llm"
    assert len(llm.calls) == 3
    categories = {f.category for f in findings}
    assert categories == {
        FindingCategory.SECURITY,
        FindingCategory.PERFORMANCE,
        FindingCategory.DOCUMENTATION,
    }
