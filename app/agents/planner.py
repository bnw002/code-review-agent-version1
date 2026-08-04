from typing import Any

from app.agents.context import AgentContext
from app.core.ports.llm_client import LLMClientPort
from app.prompts.manager import PromptManager
from app.tools.executor import Observation


def _format_observation(obs: Observation) -> str:
    outcome = f"ok: {obs.result}" if obs.success else f"error: {obs.error}"
    return f"- {obs.tool_name}: {outcome}"


class ReActStepPlanner:
    """Single-step reasoning within one task's ReAct loop — distinct from
    `TaskPlanner` (pre-execution task-graph decomposition). Named
    `ReActStepPlanner`, not `Planner`, specifically to avoid the name
    collision that once conflated the two into a single class."""

    def __init__(self, llm_client: LLMClientPort, prompts: PromptManager) -> None:
        self._llm_client = llm_client
        self._prompts = prompts

    async def next_action(self, context: AgentContext) -> dict[str, Any]:
        observations_text = (
            "\n".join(_format_observation(obs) for obs in context.observations)
            or "(none yet)"
        )
        rendered = self._prompts.render(
            "react_planner.v1", diff=context.diff, observations=observations_text
        )
        response = await self._llm_client.complete(
            system=rendered.system, messages=rendered.messages
        )
        return self._prompts.parse_action(response.content)
