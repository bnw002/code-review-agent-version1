from app.core.entities.finding import Finding, FindingCategory
from app.core.entities.review_context import ReviewContext
from app.core.ports.llm_client import LLMClientPort
from app.prompts.manager import PromptManager
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.review_engines._common import build_findings


class DocumentationReviewEngine:
    engine_id = FindingCategory.DOCUMENTATION.value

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
        rendered = self._prompts.render("documentation_review.v1", diff=ctx.diff)
        response = await self._llm_client.complete(
            system=rendered.system, messages=rendered.messages
        )
        raw_items = self._prompts.parse_findings(response.content)
        return build_findings(
            raw_items,
            review_id=ctx.review_id,
            category=FindingCategory.DOCUMENTATION,
            confidence_scorer=self._confidence_scorer,
        )
