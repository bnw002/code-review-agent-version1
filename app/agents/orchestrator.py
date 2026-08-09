from app.agents.context import AgentContext
from app.agents.react import ReActLoop
from app.agents.report import ReportGenerator
from app.core.entities.finding import Finding
from app.core.entities.review import Review, ReviewStatus
from app.core.entities.review_context import ReviewContext
from app.core.exceptions import CostBudgetExceededError
from app.core.ports.events import EventPublisherPort
from app.core.ports.finding_repository import FindingRepositoryPort
from app.core.ports.review_engine import ReviewEnginePort
from app.core.ports.review_repository import ReviewRepositoryPort
from app.core.ports.review_task_repository import ReviewTaskRepositoryPort
from app.core.ports.task_planner import TaskPlannerPort


class ReviewEngineRegistry:
    def __init__(self, engines: list[ReviewEnginePort]) -> None:
        self._engines = {engine.engine_id: engine for engine in engines}

    def all(self) -> list[ReviewEnginePort]:
        return list(self._engines.values())

    def engine_ids(self) -> list[str]:
        return list(self._engines.keys())

    def get(self, engine_id: str) -> ReviewEnginePort | None:
        return self._engines.get(engine_id)


class ReviewOrchestrator:
    """Owns the lifecycle of a single Review end-to-end (SPEC §11.3)."""

    def __init__(
        self,
        task_planner: TaskPlannerPort,
        react_loop: ReActLoop,
        review_repository: ReviewRepositoryPort,
        finding_repository: FindingRepositoryPort,
        review_task_repository: ReviewTaskRepositoryPort,
        engine_registry: ReviewEngineRegistry,
        report_generator: ReportGenerator,
        event_publisher: EventPublisherPort,
    ) -> None:
        self._task_planner = task_planner
        self._react_loop = react_loop
        self._review_repository = review_repository
        self._finding_repository = finding_repository
        self._review_task_repository = review_task_repository
        self._engine_registry = engine_registry
        self._report_generator = report_generator
        self._event_publisher = event_publisher

    async def run_review(
        self, review: Review, diff: str, target_path: str | None = None
    ) -> tuple[Review, str]:
        await self._review_repository.update_status(review.id, ReviewStatus.RUNNING)
        await self._event_publisher.publish(
            f"review.{review.id}",
            {"event": "progress", "stage": "started", "completed": 0, "total": 0},
        )

        review_ctx = ReviewContext(
            review_id=review.id,
            repository_id=review.repository_id,
            diff=diff,
            target_path=target_path,
        )
        agent_ctx = AgentContext(review_id=review.id, diff=diff)

        # Default guards against an UnboundLocalError in `finally` if
        # task_planner.plan() itself raises before `status` is ever
        # assigned — the same ordering bug class the reference project's
        # own history records fixing once already.
        status = ReviewStatus.FAILED
        findings: list[Finding] = []
        try:
            task_graph = await self._task_planner.plan(
                review_ctx, self._engine_registry.engine_ids()
            )
            total = len(task_graph.tasks)
            for i, task in enumerate(task_graph.tasks):
                engine = self._engine_registry.get(task.engine_id)
                if engine is None:
                    continue
                review_task = await self._review_task_repository.create(
                    review.id, task.engine_id
                )
                await self._review_task_repository.mark_running(review_task.id)
                try:
                    findings.extend(await engine.analyze(review_ctx))
                except CostBudgetExceededError:
                    await self._review_task_repository.mark_failed(review_task.id)
                    raise
                except Exception:
                    # One engine failing must not fail the whole review
                    # (SPEC §11.3) — the other engines' tasks still run.
                    await self._review_task_repository.mark_failed(review_task.id)
                    await self._event_publisher.publish(
                        f"review.{review.id}",
                        {"event": "engine_failed", "engine_id": task.engine_id},
                    )
                else:
                    await self._review_task_repository.mark_completed(review_task.id)
                await self._event_publisher.publish(
                    f"review.{review.id}",
                    {
                        "event": "progress",
                        "stage": task.engine_id,
                        "completed": i + 1,
                        "total": total,
                    },
                )

            agent_ctx = await self._react_loop.run(agent_ctx, review_ctx)
            status = (
                ReviewStatus.COMPLETED
                if agent_ctx.final_answer is not None
                else ReviewStatus.FAILED
            )
        except CostBudgetExceededError:
            status = ReviewStatus.PARTIAL_BUDGET_EXCEEDED
        finally:
            # Partial results always persist, regardless of exit path
            # (SPEC §11.3) — a failed/timed-out/budget-exceeded review
            # still has whatever findings were gathered before the
            # failure, not silently discarded.
            if findings:
                findings = await self._finding_repository.create_many(findings)
            report_markdown = await self._report_generator.generate(review, findings)
            await self._review_repository.update_status(review.id, status)
            await self._event_publisher.publish(
                f"review.{review.id}",
                # `status` carries the real terminal outcome (completed,
                # failed, or partial_budget_exceeded) — WITHOUT it, every
                # WS subscriber received an event literally named
                # "completed" regardless of how the review actually
                # ended, which is exactly the fabricated-status class of
                # bug this project's own conventions forbid (frontend
                # `ReviewProgress` was unconditionally rendering
                # "completed" off this event name alone until this fix).
                {
                    "event": "completed",
                    "status": status.value,
                    "findings_count": len(findings),
                },
            )

        return review, report_markdown
