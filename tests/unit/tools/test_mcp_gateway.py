import httpx
import pytest
import respx

from app.core.exceptions import MCPUnavailableError
from app.tools.mcp.gateway import AccessPolicyDeniedError, MCPGateway


async def test_disallowed_operation_is_denied() -> None:
    gateway = MCPGateway(server_url="http://mcp.test", timeout_s=5.0)
    with pytest.raises(AccessPolicyDeniedError):
        await gateway.call("run_arbitrary_shell_command")


@respx.mock
async def test_allowed_operation_succeeds() -> None:
    respx.post("http://mcp.test/call").mock(
        return_value=httpx.Response(200, json={"diff": "+ x = 1"})
    )
    gateway = MCPGateway(server_url="http://mcp.test", timeout_s=5.0)

    result = await gateway.call(
        "get_pull_request_diff",
        installation_id="1",
        owner="acme",
        repo="widgets",
        pr_number=1,
    )

    assert result == {"diff": "+ x = 1"}


@respx.mock
async def test_mcp_unavailable_translates_http_error() -> None:
    respx.post("http://mcp.test/call").mock(
        side_effect=httpx.ConnectError("connection refused")
    )
    gateway = MCPGateway(server_url="http://mcp.test", timeout_s=5.0)

    with pytest.raises(MCPUnavailableError):
        await gateway.call("get_installation_token", installation_id="1")


@respx.mock
async def test_circuit_breaker_opens_after_five_consecutive_mcp_failures() -> None:
    respx.post("http://mcp.test/call").mock(
        side_effect=httpx.ConnectError("connection refused")
    )
    gateway = MCPGateway(server_url="http://mcp.test", timeout_s=5.0)

    for _ in range(5):
        with pytest.raises(MCPUnavailableError):
            await gateway.call("get_installation_token", installation_id="1")

    assert gateway._breaker.is_open
