import ast
from dataclasses import replace

from app.core.entities.finding import Finding, FindingCategory
from app.core.entities.review_context import ReviewContext
from app.core.ports.llm_client import LLMClientPort
from app.prompts.manager import PromptManager
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.review_engines._common import build_findings

_MAX_PATCH_LINES = 60  # SPEC §11.3 default


class RefactoringEngine:
    engine_id = FindingCategory.REFACTORING.value

    def __init__(
        self,
        llm_client: LLMClientPort,
        prompts: PromptManager,
        confidence_scorer: ConfidenceScorer,
    ) -> None:
        self._llm_client = llm_client
        self._prompts = prompts
        self._confidence_scorer = confidence_scorer

    async def analyze(self, ctx: ReviewContext) -> list[Finding]:
        rendered = self._prompts.render("refactoring.v1", diff=ctx.diff)
        response = await self._llm_client.complete(
            system=rendered.system, messages=rendered.messages
        )
        raw_items = self._prompts.parse_findings(response.content)
        for item in raw_items:
            # Refactoring suggestions are advisory, never a defect
            # severity (SPEC §11.3) — the template already instructs the
            # model to supply one, but a missing key must not crash
            # build_findings.
            item.setdefault("severity", "info")

        findings = build_findings(
            raw_items,
            review_id=ctx.review_id,
            category=FindingCategory.REFACTORING,
            confidence_scorer=self._confidence_scorer,
        )
        return [self._validate_or_strip_patch(finding) for finding in findings]

    def _validate_or_strip_patch(self, finding: Finding) -> Finding:
        patch = finding.suggested_patch
        if patch is None:
            return finding
        if len(patch.splitlines()) > _MAX_PATCH_LINES or not self._parses(patch):
            # Discard the invalid/oversized patch, keep the finding and
            # its rationale (SPEC §11.3) — never drop the finding itself,
            # and never surface a broken diff to a human.
            return replace(finding, suggested_patch=None)
        return finding

    @staticmethod
    def _parses(patch: str) -> bool:
        try:
            ast.parse(patch)
            return True
        except SyntaxError:
            return False
