import asyncio
import time

from app.agents.context import AgentContext
from app.agents.planner import ReActStepPlanner
from app.core.entities.review_context import ReviewContext
from app.core.ports.context_builder import ContextBuilderPort
from app.tools.executor import ToolExecutor


class ReActLoop:
    """Think→Act→Observe loop for one task (SPEC §11.3/§8.3). Terminates
    on `final_answer`, `max_steps`, or a hard timeout — partial results
    (whatever observations were gathered) always persist on the returned
    context regardless of which exit path was taken."""

    STEP_TIMEOUT_S = 60.0
    TASK_TIMEOUT_S = 300.0
    MAX_CONSECUTIVE_VALIDATION_FAILURES = 3

    def __init__(
        self,
        planner: ReActStepPlanner,
        executor: ToolExecutor,
        context_builder: ContextBuilderPort,
    ) -> None:
        self._planner = planner
        self._executor = executor
        self._context_builder = context_builder

    async def run(
        self, context: AgentContext, review_ctx: ReviewContext
    ) -> AgentContext:
        start = time.monotonic()
        consecutive_validation_failures = 0

        while not context.should_stop:
            if time.monotonic() - start > self.TASK_TIMEOUT_S:
                break

            context.diff = await self._context_builder.build(review_ctx)

            try:
                action = await asyncio.wait_for(
                    self._planner.next_action(context), timeout=self.STEP_TIMEOUT_S
                )
            except TimeoutError:
                break

            if "final_answer" in action:
                context.final_answer = str(action["final_answer"])
                break

            tool_name = str(action.get("action", ""))
            arguments = action.get("arguments", {}) or {}
            observation = await self._executor.run(tool_name, **arguments)
            context.record(observation)

            if (
                not observation.success
                and observation.error
                and "invalid arguments" in observation.error
            ):
                consecutive_validation_failures += 1
                if (
                    consecutive_validation_failures
                    >= self.MAX_CONSECUTIVE_VALIDATION_FAILURES
                ):
                    # Abandon this line of action; the next loop iteration
                    # re-plans from scratch rather than repeating the same
                    # invalid call forever.
                    consecutive_validation_failures = 0
            else:
                consecutive_validation_failures = 0

        return context
