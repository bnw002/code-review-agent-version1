from app.core.entities.review_context import ReviewContext
from app.core.entities.task_graph import Task, TaskGraph
from app.core.ports.repository_config_repository import RepositoryConfigRepositoryPort
from app.core.ports.task_planner import TaskPlannerPort

# Distinct from ReActStepPlanner (single-step reasoning within one task) —
# this decomposes a review into its task graph *before* any ReAct step
# runs (SPEC §11.3/§8.3).
_GENERIC_LLM_ONLY_ENGINE_ID = "generic_llm"


class TaskPlanner(TaskPlannerPort):
    def __init__(self, config_repository: RepositoryConfigRepositoryPort) -> None:
        self._config_repository = config_repository

    async def plan(
        self, ctx: ReviewContext, available_engine_ids: list[str]
    ) -> TaskGraph:
        try:
            config = await self._config_repository.get(ctx.repository_id)
        except Exception:
            # Repository-config fetch failure falls back to global
            # defaults (every available engine), logged by the caller,
            # not a hard failure (SPEC §11.3).
            config = None

        if config is not None and config.enabled_engines:
            enabled = [e for e in config.enabled_engines if e in available_engine_ids]
        else:
            enabled = list(available_engine_ids)

        if not enabled:
            # Never zero tasks (FR-CORE-08): an unsupported/unconfigured
            # language still gets a completed review via the generic
            # LLM-only fallback engine, which the composition root MUST
            # register under this exact id.
            return TaskGraph(
                tasks=(Task(task_id="t0", engine_id=_GENERIC_LLM_ONLY_ENGINE_ID),)
            )

        tasks = tuple(
            Task(task_id=f"t{i}", engine_id=engine_id)
            for i, engine_id in enumerate(enabled)
        )
        return TaskGraph(tasks=tasks)
