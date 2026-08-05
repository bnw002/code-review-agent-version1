import json
from pathlib import Path
from uuid import uuid4

from app.core.entities.finding import FindingCategory
from app.core.entities.review_context import ReviewContext
from app.core.ports.llm_client import LLMClientPort, LLMResponse
from app.prompts.manager import PromptManager
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.review_engines.refactoring import RefactoringEngine

_LIBRARY_DIR = (
    Path(__file__).parent.parent.parent.parent / "app" / "prompts" / "library"
)


class _FakeLLMClient(LLMClientPort):
    def __init__(self, content: str) -> None:
        self._content = content

    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        return LLMResponse(
            content=self._content,
            model="fake",
            input_tokens=1,
            output_tokens=1,
            cost_usd=0.0,
        )


def _ctx() -> ReviewContext:
    return ReviewContext(review_id=uuid4(), repository_id=uuid4(), diff="+ x = 1")


def _finding_payload(suggested_patch: str | None) -> str:
    return json.dumps(
        [
            {
                "file_path": "app/foo.py",
                "line_start": 1,
                "line_end": 2,
                "message": "extract this into a helper",
                "self_confidence": 0.8,
                "rule_id": "refactor-extract",
                "suggested_patch": suggested_patch,
            }
        ]
    )


async def test_unparseable_patch_is_discarded_rationale_kept() -> None:
    llm = _FakeLLMClient(_finding_payload("def f(:\n    pass"))  # invalid syntax
    engine = RefactoringEngine(llm, PromptManager(_LIBRARY_DIR), ConfidenceScorer())

    findings = await engine.analyze(_ctx())

    assert len(findings) == 1
    assert findings[0].suggested_patch is None
    assert findings[0].message  # rationale survives


async def test_patch_over_60_lines_is_discarded() -> None:
    oversized_patch = "\n".join(f"line_{i} = {i}" for i in range(61))
    llm = _FakeLLMClient(_finding_payload(oversized_patch))
    engine = RefactoringEngine(llm, PromptManager(_LIBRARY_DIR), ConfidenceScorer())

    findings = await engine.analyze(_ctx())

    assert findings[0].suggested_patch is None


async def test_valid_small_patch_is_kept() -> None:
    llm = _FakeLLMClient(_finding_payload("x = 1"))
    engine = RefactoringEngine(llm, PromptManager(_LIBRARY_DIR), ConfidenceScorer())

    findings = await engine.analyze(_ctx())

    assert findings[0].suggested_patch == "x = 1"
    assert findings[0].category == FindingCategory.REFACTORING
    assert engine.engine_id == "refactoring"


async def test_null_patch_is_kept_as_null() -> None:
    llm = _FakeLLMClient(_finding_payload(None))
    engine = RefactoringEngine(llm, PromptManager(_LIBRARY_DIR), ConfidenceScorer())

    findings = await engine.analyze(_ctx())

    assert findings[0].suggested_patch is None
