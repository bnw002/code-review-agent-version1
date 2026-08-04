from typing import Any

from app.tools.executor import ToolExecutor


class _EchoTool:
    name = "echo"

    def validate_arguments(self, **kwargs: Any) -> list[str]:
        if "text" not in kwargs:
            return ["missing required argument: text"]
        return []

    async def execute(self, **kwargs: Any) -> Any:
        return kwargs["text"]


class _CrashingTool:
    name = "crasher"

    def validate_arguments(self, **kwargs: Any) -> list[str]:
        return []

    async def execute(self, **kwargs: Any) -> Any:
        raise RuntimeError("boom")


async def test_unknown_tool_returns_structured_observation_not_raise() -> None:
    executor = ToolExecutor(tools={})
    observation = await executor.run("nonexistent")
    assert observation.success is False
    assert "unknown tool" in (observation.error or "")


async def test_malformed_arguments_rejected_before_execution() -> None:
    executor = ToolExecutor(tools={"echo": _EchoTool()})
    observation = await executor.run("echo")
    assert observation.success is False
    assert "invalid arguments" in (observation.error or "")


async def test_valid_call_succeeds() -> None:
    executor = ToolExecutor(tools={"echo": _EchoTool()})
    observation = await executor.run("echo", text="hello")
    assert observation.success is True
    assert observation.result == "hello"


async def test_tool_exception_becomes_observation_not_raised() -> None:
    executor = ToolExecutor(tools={"crasher": _CrashingTool()})
    observation = await executor.run("crasher")
    assert observation.success is False
    assert "boom" in (observation.error or "")
