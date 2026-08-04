from app.core.entities.finding import Finding, FindingSeverity
from app.core.entities.review import Review
from app.core.ports.github_integration import GitHubIntegrationPort
from app.core.ports.llm_client import LLMClientPort
from app.prompts.manager import PromptManager

_SEVERITY_RANK = {
    FindingSeverity.CRITICAL: 4,
    FindingSeverity.HIGH: 3,
    FindingSeverity.MEDIUM: 2,
    FindingSeverity.LOW: 1,
    FindingSeverity.INFO: 0,
}


class ReportGenerator:
    """Aggregates scored findings into a human-readable Markdown report
    (SPEC §11.3). A zero-finding review still produces a valid report,
    never an error (Plan `CRA-P4-08` AC). The executive-summary
    paragraph (via `report_summary.v1`) is best-effort: an LLM failure
    there must never fail report generation itself, so `llm_client` is
    optional and any error falls back to omitting just that paragraph —
    a deliberate deviation from the reference's sync-only signature,
    made so `report_summary.v1` (already required by `PromptManager`)
    has a genuine caller instead of being unused."""

    def __init__(
        self, prompts: PromptManager, llm_client: LLMClientPort | None = None
    ) -> None:
        self._prompts = prompts
        self._llm_client = llm_client

    async def generate(self, review: Review, findings: list[Finding]) -> str:
        if not findings:
            return "# Code Review Report\n\nNo issues found."

        lines = ["# Code Review Report", ""]
        summary = await self._try_generate_summary(findings)
        if summary:
            lines.extend([summary, ""])

        lines.append(f"**{len(findings)} finding(s):**")
        lines.append("")
        for finding in sorted(
            findings, key=lambda f: (-_SEVERITY_RANK[f.severity], f.file_path)
        ):
            lines.append(self._format_finding(finding))
        return "\n".join(lines)

    async def _try_generate_summary(self, findings: list[Finding]) -> str | None:
        if self._llm_client is None:
            return None
        try:
            findings_summary = "\n".join(
                f"- [{f.severity.value}] {f.category.value}: {f.message}"
                for f in findings[:20]
            )
            rendered = self._prompts.render(
                "report_summary.v1",
                finding_count=len(findings),
                findings_summary=findings_summary,
            )
            response = await self._llm_client.complete(
                system=rendered.system, messages=rendered.messages
            )
            return response.content.strip()
        except Exception:
            return None

    @staticmethod
    def _format_finding(finding: Finding) -> str:
        return (
            f"- **{finding.severity.value.upper()}** "
            f"`{finding.file_path}:{finding.line_start}` — {finding.message}"
        )


class ResultFormatter:
    """Posts the rendered report to GitHub (SPEC §11.3) — the
    GitHub-comment half of FR-AN-08's "human-readable" requirement; the
    JSON/machine-readable half is served directly by the reviews API
    (Epic P6), not duplicated here."""

    def __init__(self, github: GitHubIntegrationPort) -> None:
        self._github = github

    async def post_to_github(
        self,
        *,
        installation_id: str,
        owner: str,
        repo: str,
        pr_number: int,
        report_markdown: str,
    ) -> None:
        await self._github.post_review_comment(
            installation_id, owner, repo, pr_number, report_markdown
        )
