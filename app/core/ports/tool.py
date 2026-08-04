from typing import Any, Protocol


class ToolPort(Protocol):
    """A single invokable tool (SPEC §13.3: Protocol classes carry a `*Port`
    suffix; this was named bare `Tool` in an earlier draft and corrected)."""

    name: str

    async def execute(self, **kwargs: Any) -> Any: ...

    def validate_arguments(self, **kwargs: Any) -> list[str]: ...
