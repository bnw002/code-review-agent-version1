from app.core.entities.finding import Finding, FindingCategory
from app.core.entities.review_context import ReviewContext
from app.core.ports.llm_client import LLMClientPort
from app.prompts.manager import PromptManager
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.review_engines._common import build_findings
from app.tools.static_analysis.layer import StaticAnalysisLayer


class SecurityReviewEngine:
    engine_id = FindingCategory.SECURITY.value

    def __init__(
        self,
        llm_client: LLMClientPort,
        prompts: PromptManager,
        static_analysis: StaticAnalysisLayer,
        confidence_scorer: ConfidenceScorer,
    ) -> None:
        self._llm_client = llm_client
        self._prompts = prompts
        self._static_analysis = static_analysis
        self._confidence_scorer = confidence_scorer

    async def analyze(self, ctx: ReviewContext) -> list[Finding]:
        static_results = await self._static_analysis.run_all(ctx.target_path or ".")
        static_output = "\n".join(
            f"[{r.tool}] {r.output or r.skipped_reason}" for r in static_results
        )
        rendered = self._prompts.render(
            "security_review.v1", diff=ctx.diff, static_analysis_output=static_output
        )
        response = await self._llm_client.complete(
            system=rendered.system, messages=rendered.messages
        )
        raw_items = self._prompts.parse_findings(response.content)
        return build_findings(
            raw_items,
            review_id=ctx.review_id,
            category=FindingCategory.SECURITY,
            confidence_scorer=self._confidence_scorer,
            static_analysis_results=static_results,
        )
