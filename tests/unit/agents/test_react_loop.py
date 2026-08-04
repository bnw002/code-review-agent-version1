import asyncio
import json
from pathlib import Path
from uuid import uuid4

from app.agents.context import AgentContext, ContextBuilder
from app.agents.planner import ReActStepPlanner
from app.agents.react import ReActLoop
from app.core.entities.review_context import ReviewContext
from app.core.ports.llm_client import LLMClientPort, LLMResponse
from app.prompts.manager import PromptManager
from app.tools.executor import ToolExecutor

_LIBRARY_DIR = (
    Path(__file__).parent.parent.parent.parent / "app" / "prompts" / "library"
)


class _SequencedLLMClient(LLMClientPort):
    """Returns one fixed response body per call, in order; repeats the
    last one if called more times than provided (keeps runaway loops from
    raising IndexError instead of terminating via max_steps)."""

    def __init__(self, contents: list[str]) -> None:
        self._contents = contents
        self.call_count = 0

    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        index = min(self.call_count, len(self._contents) - 1)
        content = self._contents[index]
        self.call_count += 1
        return LLMResponse(
            content=content, model="fake", input_tokens=1, output_tokens=1, cost_usd=0.0
        )


class _SlowLLMClient(LLMClientPort):
    def __init__(self, delay_s: float) -> None:
        self._delay_s = delay_s

    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        await asyncio.sleep(self._delay_s)
        return LLMResponse(
            content=json.dumps({"final_answer": "too late"}),
            model="fake",
            input_tokens=1,
            output_tokens=1,
            cost_usd=0.0,
        )


def _review_ctx() -> ReviewContext:
    return ReviewContext(review_id=uuid4(), repository_id=uuid4(), diff="+ x = 1")


async def test_react_loop_terminates_on_final_answer() -> None:
    llm = _SequencedLLMClient([json.dumps({"final_answer": "no issues found"})])
    planner = ReActStepPlanner(llm, PromptManager(_LIBRARY_DIR))
    loop = ReActLoop(planner, ToolExecutor(tools={}), ContextBuilder())
    context = AgentContext(review_id=uuid4(), diff="+ x = 1")

    result = await loop.run(context, _review_ctx())

    assert result.final_answer == "no issues found"
    assert llm.call_count == 1


async def test_react_loop_records_tool_observation_before_final_answer() -> None:
    llm = _SequencedLLMClient(
        [
            json.dumps({"action": "unknown_tool", "arguments": {}}),
            json.dumps({"final_answer": "done after one tool call"}),
        ]
    )
    planner = ReActStepPlanner(llm, PromptManager(_LIBRARY_DIR))
    loop = ReActLoop(planner, ToolExecutor(tools={}), ContextBuilder())
    context = AgentContext(review_id=uuid4(), diff="+ x = 1")

    result = await loop.run(context, _review_ctx())

    assert result.final_answer == "done after one tool call"
    assert len(result.observations) == 1
    assert result.observations[0].success is False
    assert result.observations[0].error == "unknown tool: unknown_tool"


async def test_react_loop_terminates_on_max_steps_when_no_final_answer_emitted() -> (
    None
):
    llm = _SequencedLLMClient([json.dumps({"action": "unknown_tool", "arguments": {}})])
    planner = ReActStepPlanner(llm, PromptManager(_LIBRARY_DIR))
    loop = ReActLoop(planner, ToolExecutor(tools={}), ContextBuilder())
    context = AgentContext(review_id=uuid4(), diff="+ x = 1", max_steps=3)

    result = await loop.run(context, _review_ctx())

    assert result.final_answer is None
    assert result.step_count == 3
    assert len(result.observations) == 3


async def test_react_loop_terminates_on_step_timeout() -> None:
    llm = _SlowLLMClient(delay_s=1.0)
    planner = ReActStepPlanner(llm, PromptManager(_LIBRARY_DIR))
    loop = ReActLoop(planner, ToolExecutor(tools={}), ContextBuilder())
    loop.STEP_TIMEOUT_S = 0.05
    context = AgentContext(review_id=uuid4(), diff="+ x = 1")

    result = await loop.run(context, _review_ctx())

    assert result.final_answer is None
    assert result.step_count == 0
