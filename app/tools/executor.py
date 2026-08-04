from dataclasses import dataclass
from typing import Any

from app.core.ports.tool import ToolPort


@dataclass(frozen=True, slots=True)
class Observation:
    tool_name: str
    success: bool
    result: Any = None
    error: str | None = None


class ToolExecutor:
    """Uniform tool invocation (SPEC §11.3): validates arguments before
    execution and never raises — every outcome (unknown tool, invalid
    arguments, or an exception from the tool itself) becomes a structured
    `Observation` the ReAct loop can reason about (Plan `CRA-P4-02`)."""

    def __init__(self, tools: dict[str, ToolPort]) -> None:
        self._tools = tools

    async def run(self, tool_name: str, **kwargs: Any) -> Observation:
        tool = self._tools.get(tool_name)
        if tool is None:
            return Observation(
                tool_name=tool_name, success=False, error=f"unknown tool: {tool_name}"
            )

        errors = tool.validate_arguments(**kwargs)
        if errors:
            return Observation(
                tool_name=tool_name,
                success=False,
                error=f"invalid arguments: {'; '.join(errors)}",
            )

        try:
            result = await tool.execute(**kwargs)
        except Exception as exc:
            # Deliberately broad: any tool failure must degrade to an
            # Observation, never propagate and abort the ReAct loop
            # (SPEC §11.3).
            return Observation(tool_name=tool_name, success=False, error=str(exc))

        return Observation(tool_name=tool_name, success=True, result=result)
