from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.core.exceptions import ExternalServiceError, MCPUnavailableError
from app.core.ports.mcp_gateway import MCPGatewayPort
from app.utils.retry import CircuitBreaker, with_retry


class AccessPolicyDeniedError(ExternalServiceError):
    error_code = "mcp_access_policy_denied"


class MCPGateway(MCPGatewayPort):
    """Sole entry point for GitHub MCP tool calls (SPEC §11.3) — enforces
    an allow-listed operation set so no caller can smuggle an arbitrary
    MCP operation through, and applies retry/circuit-breaking (SPEC
    §20.4/§20.6) shared with the LLM client via app.utils.retry."""

    _ALLOWED_OPERATIONS = {
        "get_pull_request_diff",
        "post_review_comment",
        "get_installation_token",
        "list_branches",
        "list_pull_requests",
    }

    def __init__(self, server_url: str, timeout_s: float) -> None:
        self._client = httpx.AsyncClient(base_url=server_url, timeout=timeout_s)
        self._breaker = CircuitBreaker()
        self._call_with_retry: Callable[
            [str, dict[str, Any]], Awaitable[dict[str, Any]]
        ] = with_retry(
            max_attempts=1,
            retryable=(MCPUnavailableError,),
            circuit_breaker=self._breaker,
        )(
            self._do_call
        )

    async def _do_call(self, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self._client.post(
                "/call", json={"operation": operation, "params": params}
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise MCPUnavailableError(str(exc)) from exc
        result: dict[str, Any] = response.json()
        return result

    async def call(self, operation: str, **params: Any) -> dict[str, Any]:
        if operation not in self._ALLOWED_OPERATIONS:
            raise AccessPolicyDeniedError(
                f"MCP operation not allow-listed: {operation}"
            )
        return await self._call_with_retry(operation, params)
