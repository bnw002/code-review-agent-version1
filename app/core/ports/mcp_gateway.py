from typing import Any, Protocol


class MCPGatewayPort(Protocol):
    """Single policy-enforcing entry point for GitHub MCP tool calls
    (SPEC §11.3) — auth scoping, rate limiting, and an allow-listed
    operation set live behind this one call() method."""

    async def call(self, operation: str, **params: Any) -> dict[str, Any]: ...
