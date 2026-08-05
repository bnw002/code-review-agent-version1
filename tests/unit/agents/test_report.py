from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from app.agents.report import ReportGenerator, ResultFormatter
from app.core.entities.finding import Finding, FindingCategory, FindingSeverity
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.ports.llm_client import LLMClientPort, LLMResponse
from app.prompts.manager import PromptManager

_LIBRARY_DIR = (
    Path(__file__).parent.parent.parent.parent / "app" / "prompts" / "library"
)


class _FakeLLMClient(LLMClientPort):
    def __init__(self, content: str | None = None, *, raises: bool = False) -> None:
        self._content = content
        self._raises = raises

    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        if self._raises:
            raise RuntimeError("llm unavailable")
        return LLMResponse(
            content=self._content or "",
            model="fake",
            input_tokens=1,
            output_tokens=1,
            cost_usd=0.0,
        )


def _review() -> Review:
    return Review(
        id=uuid4(),
        repository_id=uuid4(),
        requested_by=uuid4(),
        target_type=ReviewTargetType.PULL_REQUEST,
        status=ReviewStatus.RUNNING,
        started_at=datetime.now(UTC),
    )


def _finding(*, severity: FindingSeverity, file_path: str = "app/foo.py") -> Finding:
    return Finding(
        id=uuid4(),
        review_id=uuid4(),
        category=FindingCategory.SECURITY,
        severity=severity,
        file_path=file_path,
        line_start=1,
        line_end=2,
        message="a problem",
        confidence_score=0.9,
        created_at=datetime.now(UTC),
    )


async def test_generate_with_no_findings_returns_fixed_message_without_llm_call() -> (
    None
):
    generator = ReportGenerator(PromptManager(_LIBRARY_DIR), llm_client=None)

    report = await generator.generate(_review(), [])

    assert report == "# Code Review Report\n\nNo issues found."


async def test_generate_without_llm_client_omits_summary_but_lists_findings() -> None:
    generator = ReportGenerator(PromptManager(_LIBRARY_DIR), llm_client=None)
    findings = [_finding(severity=FindingSeverity.HIGH)]

    report = await generator.generate(_review(), findings)

    assert "1 finding(s):" in report
    assert "**HIGH**" in report
    assert "app/foo.py:1" in report


async def test_generate_with_llm_client_includes_summary_paragraph() -> None:
    llm = _FakeLLMClient("Executive summary text.")
    generator = ReportGenerator(PromptManager(_LIBRARY_DIR), llm_client=llm)
    findings = [_finding(severity=FindingSeverity.HIGH)]

    report = await generator.generate(_review(), findings)

    assert "Executive summary text." in report


async def test_generate_falls_back_silently_when_llm_client_raises() -> None:
    llm = _FakeLLMClient(raises=True)
    generator = ReportGenerator(PromptManager(_LIBRARY_DIR), llm_client=llm)
    findings = [_finding(severity=FindingSeverity.HIGH)]

    report = await generator.generate(_review(), findings)

    assert "1 finding(s):" in report


async def test_generate_sorts_findings_by_severity_then_file_path() -> None:
    generator = ReportGenerator(PromptManager(_LIBRARY_DIR), llm_client=None)
    findings = [
        _finding(severity=FindingSeverity.LOW, file_path="z.py"),
        _finding(severity=FindingSeverity.CRITICAL, file_path="a.py"),
        _finding(severity=FindingSeverity.HIGH, file_path="b.py"),
    ]

    report = await generator.generate(_review(), findings)

    critical_idx = report.index("**CRITICAL**")
    high_idx = report.index("**HIGH**")
    low_idx = report.index("**LOW**")
    assert critical_idx < high_idx < low_idx


class _RecordingGitHub:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str, int, str]] = []

    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        raise NotImplementedError

    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None:
        self.calls.append((installation_id, owner, repo, pr_number, body))

    async def get_installation_token(self, installation_id: str) -> str:
        raise NotImplementedError

    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]:
        raise NotImplementedError

    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]:
        raise NotImplementedError


async def test_result_formatter_posts_report_to_github() -> None:
    github = _RecordingGitHub()
    formatter = ResultFormatter(github)

    await formatter.post_to_github(
        installation_id="inst-1",
        owner="acme",
        repo="widgets",
        pr_number=7,
        report_markdown="# report",
    )

    assert github.calls == [("inst-1", "acme", "widgets", 7, "# report")]
