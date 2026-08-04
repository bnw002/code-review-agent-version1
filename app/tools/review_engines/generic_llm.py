from app.core.entities.finding import Finding, FindingCategory
from app.core.entities.review_context import ReviewContext
from app.core.ports.llm_client import LLMClientPort
from app.prompts.manager import PromptManager
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.review_engines._common import build_findings

# Template name -> category it produces, when this engine substitutes for
# every category-specific engine on an unsupported language (FR-CORE-08).
_TEMPLATE_CATEGORIES = (
    ("security_review.v1", FindingCategory.SECURITY),
    ("performance_review.v1", FindingCategory.PERFORMANCE),
    ("documentation_review.v1", FindingCategory.DOCUMENTATION),
)


class GenericLLMReviewEngine:
    """The `TaskPlanner`'s "never zero tasks" fallback (FR-CORE-08) for
    unsupported languages — genuinely general-purpose, not the reference
    implementation's first draft (which silently ran only the security
    template despite its own docstring claiming otherwise, discovered
    only by tracing the actual call graph). Runs all three category
    templates and merges their findings, since SPEC's six v1 templates
    don't define a dedicated generic one."""

    engine_id = "generic_llm"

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
        findings: list[Finding] = []
        for template_name, category in _TEMPLATE_CATEGORIES:
            # `security_review.v1` requires `static_analysis_output`, unlike
            # the other two templates — this engine has no StaticAnalysisLayer
            # dependency (matching SecurityReviewEngine being the only engine
            # that does), so it always supplies a placeholder value here.
            # str.format(**kwargs) tolerates the extra unused kwarg on the
            # other two templates, which don't reference it.
            rendered = self._prompts.render(
                template_name,
                diff=ctx.diff,
                static_analysis_output="(not available in generic fallback mode)",
            )
            response = await self._llm_client.complete(
                system=rendered.system, messages=rendered.messages
            )
            raw_items = self._prompts.parse_findings(response.content)
            findings.extend(
                build_findings(
                    raw_items,
                    review_id=ctx.review_id,
                    category=category,
                    confidence_scorer=self._confidence_scorer,
                )
            )
        return findings
