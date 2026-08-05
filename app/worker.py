from pathlib import Path
from typing import Any
from uuid import UUID

import redis.asyncio as redis
from arq import run_worker
from arq.connections import RedisSettings
from arq.typing import WorkerCoroutine, WorkerSettingsBase
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agents.context import ContextBuilder
from app.agents.orchestrator import ReviewEngineRegistry, ReviewOrchestrator
from app.agents.planner import ReActStepPlanner
from app.agents.react import ReActLoop
from app.agents.report import ReportGenerator
from app.agents.task_planner import TaskPlanner
from app.config.settings import get_settings
from app.core.entities.review import ReviewStatus
from app.observability import setup_observability
from app.prompts.manager import PromptManager
from app.repositories.finding_repository import SqlAlchemyFindingRepository
from app.repositories.llm_call_log_repository import SqlAlchemyLLMCallLog
from app.repositories.repository_config_repository import (
    SqlAlchemyRepositoryConfigRepository,
)
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository
from app.repositories.review_task_repository import SqlAlchemyReviewTaskRepository
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.cost.guard import CostGuard
from app.tools.events.redis_publisher import RedisEventPublisher
from app.tools.executor import ToolExecutor
from app.tools.github.integration import GitHubIntegration
from app.tools.github.rest_client import GithubRestClient
from app.tools.llm.logging_client import LoggingLLMClient
from app.tools.llm.openai_compatible_client import OpenAICompatibleClient
from app.tools.mcp.gateway import MCPGateway
from app.tools.review_engines.documentation import DocumentationReviewEngine
from app.tools.review_engines.generic_llm import GenericLLMReviewEngine
from app.tools.review_engines.performance import PerformanceReviewEngine
from app.tools.review_engines.security import SecurityReviewEngine
from app.tools.static_analysis.layer import StaticAnalysisLayer

_PROMPT_LIBRARY_DIR = Path(__file__).parent / "prompts" / "library"


class WorkerResources:
    """Long-lived, worker-process-wide collaborators — built once at
    process startup (`on_startup`), not per job. Only the DB session
    (transaction-scoped) and the per-review `LoggingLLMClient` wrapper
    are constructed fresh per job."""

    def __init__(self) -> None:
        settings = get_settings()
        engine = create_async_engine(settings.database.app_dsn)
        self.sessionmaker = async_sessionmaker(engine, expire_on_commit=False)

        self.static_analysis = StaticAnalysisLayer()
        self.prompts = PromptManager(_PROMPT_LIBRARY_DIR)
        self.confidence_scorer = ConfidenceScorer()

        pricing = {
            settings.llm.primary_model: (0.0, 0.0),
            settings.llm.fallback_model: (0.0, 0.0),
        }
        self.raw_llm_client = OpenAICompatibleClient(
            base_url=settings.llm.provider_base_url,
            api_key=settings.llm.api_key.get_secret_value(),
            primary_model=settings.llm.primary_model,
            fallback_model=settings.llm.fallback_model,
            pricing_usd_per_1k_tokens=pricing,
        )

        mcp_gateway = MCPGateway(
            server_url=settings.mcp.server_url, timeout_s=settings.mcp.timeout_s
        )
        rest_fallback = GithubRestClient(
            base_url=settings.github.api_base_url,
            app_id=settings.github.app_id,
            private_key=settings.github.private_key.get_secret_value(),
        )
        self.github_integration = GitHubIntegration(mcp_gateway, rest_fallback)

        self.redis_client: redis.Redis = redis.Redis.from_url(settings.redis.dsn)
        self.event_publisher = RedisEventPublisher(self.redis_client)


async def startup(ctx: dict[str, Any]) -> None:
    ctx["resources"] = WorkerResources()


async def shutdown(ctx: dict[str, Any]) -> None:
    resources: WorkerResources = ctx["resources"]
    await resources.redis_client.aclose()


async def run_pr_review(
    ctx: dict[str, Any], *, review_id: str, repository_id: str
) -> None:
    """arq job handler enqueued by the GitHub webhook (Epic P3) — fetches
    the PR diff, runs the full review pipeline, and posts the report as a
    GitHub PR comment (Plan Phase 4 exit gate: "end-to-end PR review
    posts a real GitHub review comment on a test PR").

    `repository_id` is threaded through from the enqueueing webhook
    handler (which already knows it) rather than discovered by first
    querying `review` — a real bug found by directly querying `review`
    via the actual non-superuser `app_dsn` connection with no tenant GUC
    set: every RLS'd table's policy required it to already be set, with
    no way to bootstrap it from `review_id` alone without bypassing RLS
    entirely. Set once, session-scoped (`is_local=false`, not the
    per-transaction `true` `get_tenant_scoped_session` uses for the API's
    one-transaction-per-request pattern) since this session spans many
    commits across one job."""
    resources: WorkerResources = ctx["resources"]

    async with resources.sessionmaker() as session:
        await session.execute(
            text("SELECT set_config('app.current_repository_id', :rid, false)"),
            {"rid": repository_id},
        )

        review_repository = SqlAlchemyReviewRepository(session)
        repository_repository = SqlAlchemyRepositoryRepository(session)
        finding_repository = SqlAlchemyFindingRepository(session)
        review_task_repository = SqlAlchemyReviewTaskRepository(session)
        config_repository = SqlAlchemyRepositoryConfigRepository(session)
        call_log = SqlAlchemyLLMCallLog(session)

        review = await review_repository.get(UUID(review_id))
        if review is None:
            return

        repository = await repository_repository.get(review.repository_id)
        if repository is None:
            await review_repository.update_status(review.id, ReviewStatus.FAILED)
            return

        cost_guard = CostGuard(get_settings().review.max_cost_usd_per_review)
        llm_client = LoggingLLMClient(
            resources.raw_llm_client,
            call_log,
            cost_guard,
            review_id=review.id,
            task_type="pr_review",
        )

        diff = await resources.github_integration.get_pull_request_diff(
            repository.installation_id,
            repository.owner,
            repository.name,
            review.pull_request_number or 0,
        )

        engine_registry = ReviewEngineRegistry(
            [
                SecurityReviewEngine(
                    llm_client,
                    resources.prompts,
                    resources.static_analysis,
                    resources.confidence_scorer,
                ),
                PerformanceReviewEngine(
                    llm_client, resources.prompts, resources.confidence_scorer
                ),
                DocumentationReviewEngine(
                    llm_client, resources.prompts, resources.confidence_scorer
                ),
                # Composition root MUST include this engine or the
                # TaskPlanner's FR-CORE-08 fallback path KeyErrors.
                GenericLLMReviewEngine(
                    llm_client, resources.prompts, resources.confidence_scorer
                ),
            ]
        )
        task_planner = TaskPlanner(config_repository)
        react_loop = ReActLoop(
            ReActStepPlanner(llm_client, resources.prompts),
            # No concrete Tool implementations are registered in this
            # iteration (SPEC names the Tool Executor mechanism but the
            # analysis capability itself lives in the review engines
            # above, not as ReAct tools) — the loop still terminates
            # safely via max_steps/timeout either way.
            ToolExecutor(tools={}),
            ContextBuilder(),
        )
        report_generator = ReportGenerator(resources.prompts, llm_client)
        orchestrator = ReviewOrchestrator(
            task_planner,
            react_loop,
            review_repository,
            finding_repository,
            review_task_repository,
            engine_registry,
            report_generator,
            resources.event_publisher,
        )

        _, report_markdown = await orchestrator.run_review(review, diff)

        if review.pull_request_number is not None:
            await resources.github_integration.post_review_comment(
                repository.installation_id,
                repository.owner,
                repository.name,
                review.pull_request_number,
                report_markdown,
            )


class WorkerSettings(WorkerSettingsBase):
    # Nominal inheritance from `WorkerSettingsBase` (not just structural
    # duck-typing) — mypy's Protocol matching for `type[X]` vs
    # `type[Protocol]` doesn't reliably recognize data-attribute members
    # (only methods), so without this explicit base class `run_worker`
    # would report `type[WorkerSettings]` as incompatible even though
    # this class satisfies the shape arq's Worker actually reads at
    # runtime.
    #
    # arq reads `redis_settings` as a plain attribute (a RedisSettings
    # instance), not a method — evaluated at class-body/import time, the
    # same "settings must be valid at process entry" contract app/main.py
    # already has for the API process.
    functions: list[WorkerCoroutine] = [run_pr_review]
    redis_settings = RedisSettings.from_dsn(get_settings().redis.dsn)
    # `staticmethod()` here for the same reason as `redis_settings` above:
    # a plain function assigned directly as a class attribute reads back
    # to mypy as an unbound *method* (stripping `ctx` as if it were
    # `self`), which then fails to match `StartupShutdown`'s single-`ctx`
    # signature — wrapping in `staticmethod` tells mypy this is not a
    # method descriptor.
    on_startup = staticmethod(startup)
    on_shutdown = staticmethod(shutdown)


if __name__ == "__main__":
    # `docker-compose.yml`'s worker service runs this module directly
    # (`python -m app.worker`), not the `arq` CLI — without this guard the
    # module would import, define WorkerSettings, and exit immediately
    # without ever polling the queue.
    #
    # setup_observability (CRA-P8-04) lives here, not at module level —
    # it calls prometheus_client.start_http_server, a real socket bind
    # that must happen exactly once, only when this module is the actual
    # running process, never as a side effect of `tests/integration/
    # test_worker.py` (or anything else) merely importing this module.
    setup_observability(
        service_name="cra-worker",
        logging_settings=get_settings().logging,
        metrics_port=9091,
    )
    run_worker(WorkerSettings)
