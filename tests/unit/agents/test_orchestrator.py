import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from app.agents.context import ContextBuilder
from app.agents.orchestrator import ReviewEngineRegistry, ReviewOrchestrator
from app.agents.planner import ReActStepPlanner
from app.agents.react import ReActLoop
from app.agents.report import ReportGenerator
from app.core.entities.finding import (
    Finding,
    FindingCategory,
    FindingSeverity,
    FindingStatus,
)
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.entities.review_context import ReviewContext
from app.core.entities.review_task import ReviewTask, TaskStatus
from app.core.entities.task_graph import Task, TaskGraph
from app.core.exceptions import CostBudgetExceededError
from app.core.ports.llm_client import LLMClientPort, LLMResponse
from app.prompts.manager import PromptManager
from app.tools.executor import ToolExecutor

_LIBRARY_DIR = (
    Path(__file__).parent.parent.parent.parent / "app" / "prompts" / "library"
)


class _FakeTaskPlanner:
    def __init__(self, engine_ids: list[str]) -> None:
        self._engine_ids = engine_ids

    async def plan(
        self, ctx: ReviewContext, available_engine_ids: list[str]
    ) -> TaskGraph:
        return TaskGraph(
            tasks=tuple(
                Task(task_id=f"t{i}", engine_id=engine_id)
                for i, engine_id in enumerate(self._engine_ids)
            )
        )


class _FakeReviewRepository:
    def __init__(self) -> None:
        self.status_updates: list[ReviewStatus] = []

    async def create(self, review: Review) -> Review:
        raise NotImplementedError

    async def get(self, review_id: UUID) -> Review | None:
        raise NotImplementedError

    async def update_status(self, review_id: UUID, status: ReviewStatus) -> None:
        self.status_updates.append(status)

    async def list_for_repository(self, repository_id: UUID) -> list[Review]:
        raise NotImplementedError

    async def find_by_pr_head_sha(
        self, repository_id: UUID, pull_request_number: int, head_sha: str
    ) -> Review | None:
        raise NotImplementedError

    async def list_filtered(
        self,
        repository_id: UUID,
        *,
        branch: str | None = None,
        status: str | None = None,
        started_from: datetime | None = None,
        started_to: datetime | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[Review], int]:
        raise NotImplementedError


class _FakeFindingRepository:
    def __init__(self) -> None:
        self.persisted: list[Finding] = []

    async def create_many(self, findings: list[Finding]) -> list[Finding]:
        self.persisted.extend(findings)
        return findings

    async def list_for_review(
        self,
        review_id: UUID,
        *,
        severity: str | None = None,
        category: str | None = None,
        status: str | None = None,
    ) -> list[Finding]:
        raise NotImplementedError

    async def count_for_reviews(self, review_ids: list[UUID]) -> dict[UUID, int]:
        raise NotImplementedError


class _FakeReviewTaskRepository:
    def __init__(self) -> None:
        self.tasks: dict[UUID, ReviewTask] = {}
        self.status_history: list[tuple[str, TaskStatus]] = []

    async def create(self, review_id: UUID, engine_id: str) -> ReviewTask:
        task = ReviewTask(
            id=uuid4(),
            review_id=review_id,
            engine_id=engine_id,
            status=TaskStatus.PENDING,
            started_at=datetime.now(UTC),
        )
        self.tasks[task.id] = task
        return task

    async def _mark(self, task_id: UUID, status: TaskStatus) -> None:
        task = self.tasks[task_id]
        self.status_history.append((task.engine_id, status))

    async def mark_running(self, task_id: UUID) -> None:
        await self._mark(task_id, TaskStatus.RUNNING)

    async def mark_completed(self, task_id: UUID) -> None:
        await self._mark(task_id, TaskStatus.COMPLETED)

    async def mark_failed(self, task_id: UUID) -> None:
        await self._mark(task_id, TaskStatus.FAILED)

    async def list_for_review(self, review_id: UUID) -> list[ReviewTask]:
        return [t for t in self.tasks.values() if t.review_id == review_id]


class _FakeEventPublisher:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        self.events.append((topic, payload))

    def subscribe(self, topic: str) -> Any:
        raise NotImplementedError


class _FakeEngine:
    def __init__(
        self,
        engine_id: str,
        findings: list[Finding] | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self.engine_id = engine_id
        self._findings = findings or []
        self._error = error

    async def analyze(self, ctx: ReviewContext) -> list[Finding]:
        if self._error is not None:
            raise self._error
        return self._findings


class _ImmediateFinalAnswerLLMClient(LLMClientPort):
    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        return LLMResponse(
            content=json.dumps({"final_answer": "review complete"}),
            model="fake",
            input_tokens=1,
            output_tokens=1,
            cost_usd=0.0,
        )


class _NeverFinishesLLMClient(LLMClientPort):
    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        return LLMResponse(
            content=json.dumps({"action": "unknown_tool", "arguments": {}}),
            model="fake",
            input_tokens=1,
            output_tokens=1,
            cost_usd=0.0,
        )


def _finding(category: FindingCategory) -> Finding:
    return Finding(
        id=uuid4(),
        review_id=uuid4(),
        category=category,
        severity=FindingSeverity.HIGH,
        file_path="app/foo.py",
        line_start=1,
        line_end=2,
        message="a problem",
        confidence_score=0.9,
        created_at=datetime.now(UTC),
        status=FindingStatus.OPEN,
    )


def _review() -> Review:
    return Review(
        id=uuid4(),
        repository_id=uuid4(),
        requested_by=uuid4(),
        target_type=ReviewTargetType.PULL_REQUEST,
        status=ReviewStatus.QUEUED,
        started_at=datetime.now(UTC),
        pull_request_number=1,
    )


def _react_loop(llm: LLMClientPort) -> ReActLoop:
    planner = ReActStepPlanner(llm, PromptManager(_LIBRARY_DIR))
    return ReActLoop(planner, ToolExecutor(tools={}), ContextBuilder())


async def test_orchestrator_happy_path_persists_findings_and_completes() -> None:
    review = _review()
    review_repo = _FakeReviewRepository()
    finding_repo = _FakeFindingRepository()
    review_task_repo = _FakeReviewTaskRepository()
    events = _FakeEventPublisher()
    registry = ReviewEngineRegistry(
        [
            _FakeEngine("security", [_finding(FindingCategory.SECURITY)]),
            _FakeEngine("performance", [_finding(FindingCategory.PERFORMANCE)]),
        ]
    )
    orchestrator = ReviewOrchestrator(
        _FakeTaskPlanner(["security", "performance"]),
        _react_loop(_ImmediateFinalAnswerLLMClient()),
        review_repo,
        finding_repo,
        review_task_repo,
        registry,
        ReportGenerator(PromptManager(_LIBRARY_DIR)),
        events,
    )

    result_review, report_markdown = await orchestrator.run_review(
        review, diff="+ x = 1"
    )

    assert result_review is review
    assert review_repo.status_updates == [ReviewStatus.RUNNING, ReviewStatus.COMPLETED]
    assert len(finding_repo.persisted) == 2
    assert "2 finding(s)" in report_markdown
    completed_events = [p for t, p in events.events if p.get("event") == "completed"]
    assert completed_events == [
        {"event": "completed", "status": "completed", "findings_count": 2}
    ]


async def test_orchestrator_isolates_single_engine_failure() -> None:
    review = _review()
    review_repo = _FakeReviewRepository()
    finding_repo = _FakeFindingRepository()
    review_task_repo = _FakeReviewTaskRepository()
    events = _FakeEventPublisher()
    registry = ReviewEngineRegistry(
        [
            _FakeEngine("security", error=RuntimeError("boom")),
            _FakeEngine("performance", [_finding(FindingCategory.PERFORMANCE)]),
        ]
    )
    orchestrator = ReviewOrchestrator(
        _FakeTaskPlanner(["security", "performance"]),
        _react_loop(_ImmediateFinalAnswerLLMClient()),
        review_repo,
        finding_repo,
        review_task_repo,
        registry,
        ReportGenerator(PromptManager(_LIBRARY_DIR)),
        events,
    )

    result_review, report_markdown = await orchestrator.run_review(
        review, diff="+ x = 1"
    )

    assert review_repo.status_updates[-1] == ReviewStatus.COMPLETED
    assert len(finding_repo.persisted) == 1
    assert finding_repo.persisted[0].category == FindingCategory.PERFORMANCE
    failed_events = [p for t, p in events.events if p.get("event") == "engine_failed"]
    assert failed_events == [{"event": "engine_failed", "engine_id": "security"}]


async def test_orchestrator_transitions_to_partial_budget_exceeded() -> None:
    review = _review()
    review_repo = _FakeReviewRepository()
    finding_repo = _FakeFindingRepository()
    review_task_repo = _FakeReviewTaskRepository()
    events = _FakeEventPublisher()
    registry = ReviewEngineRegistry(
        [
            _FakeEngine("security", [_finding(FindingCategory.SECURITY)]),
            _FakeEngine(
                "performance", error=CostBudgetExceededError("budget exceeded")
            ),
        ]
    )
    orchestrator = ReviewOrchestrator(
        _FakeTaskPlanner(["security", "performance"]),
        _react_loop(_ImmediateFinalAnswerLLMClient()),
        review_repo,
        finding_repo,
        review_task_repo,
        registry,
        ReportGenerator(PromptManager(_LIBRARY_DIR)),
        events,
    )

    await orchestrator.run_review(review, diff="+ x = 1")

    assert review_repo.status_updates[-1] == ReviewStatus.PARTIAL_BUDGET_EXCEEDED
    # The engine that ran before the budget-exceeding one still persisted.
    assert len(finding_repo.persisted) == 1
    assert finding_repo.persisted[0].category == FindingCategory.SECURITY
    # The published event must carry the real outcome — a WS subscriber
    # relying on the event *name* alone ("completed") would otherwise
    # never learn this review didn't fully succeed.
    completed_events = [p for t, p in events.events if p.get("event") == "completed"]
    assert completed_events == [
        {
            "event": "completed",
            "status": "partial_budget_exceeded",
            "findings_count": 1,
        }
    ]


async def test_orchestrator_marks_failed_when_react_loop_has_no_final_answer() -> None:
    review = _review()
    review_repo = _FakeReviewRepository()
    finding_repo = _FakeFindingRepository()
    review_task_repo = _FakeReviewTaskRepository()
    events = _FakeEventPublisher()
    registry = ReviewEngineRegistry(
        [_FakeEngine("security", [_finding(FindingCategory.SECURITY)])]
    )
    orchestrator = ReviewOrchestrator(
        _FakeTaskPlanner(["security"]),
        _react_loop(_NeverFinishesLLMClient()),
        review_repo,
        finding_repo,
        review_task_repo,
        registry,
        ReportGenerator(PromptManager(_LIBRARY_DIR)),
        events,
    )

    await orchestrator.run_review(review, diff="+ x = 1")

    assert review_repo.status_updates[-1] == ReviewStatus.FAILED
    # Findings gathered before the ReAct loop's outcome still persist.
    assert len(finding_repo.persisted) == 1
    completed_events = [p for t, p in events.events if p.get("event") == "completed"]
    assert completed_events == [
        {"event": "completed", "status": "failed", "findings_count": 1}
    ]
