from typing import Any

import pytest

from app.core.exceptions import MCPUnavailableError
from app.core.ports.github_rest_client import GitHubRESTClientPort
from app.core.ports.mcp_gateway import MCPGatewayPort
from app.tools.github.integration import GitHubIntegration


class _FakeMCPGateway(MCPGatewayPort):
    def __init__(self, *, unavailable: bool = False) -> None:
        self.unavailable = unavailable
        self.calls: list[str] = []

    async def call(self, operation: str, **params: Any) -> dict[str, Any]:
        self.calls.append(operation)
        if self.unavailable:
            raise MCPUnavailableError("MCP is down")
        if operation == "get_pull_request_diff":
            return {"diff": "mcp-diff"}
        if operation == "get_installation_token":
            return {"token": "mcp-token"}
        if operation == "list_branches":
            return {"branches": ["main"]}
        if operation == "list_pull_requests":
            return {"pull_requests": [{"number": 1, "title": "t"}]}
        if operation == "post_review_comment":
            return {}
        raise AssertionError(f"unexpected operation {operation}")


class _FakeRestFallback(GitHubRESTClientPort):
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        self.calls.append("get_pull_request_diff")
        return "rest-diff"

    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None:
        self.calls.append("post_review_comment")

    async def get_installation_token(self, installation_id: str) -> str:
        self.calls.append("get_installation_token")
        return "rest-token"

    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]:
        self.calls.append("list_branches")
        return ["main"]

    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]:
        self.calls.append("list_pull_requests")
        return [{"number": 1, "title": "t"}]


async def test_reads_use_mcp_when_available() -> None:
    mcp = _FakeMCPGateway()
    rest = _FakeRestFallback()
    integration = GitHubIntegration(mcp, rest)

    diff = await integration.get_pull_request_diff("1", "acme", "widgets", 1)

    assert diff == "mcp-diff"
    assert rest.calls == []


async def test_reads_fall_back_to_rest_when_mcp_unavailable() -> None:
    mcp = _FakeMCPGateway(unavailable=True)
    rest = _FakeRestFallback()
    integration = GitHubIntegration(mcp, rest)

    diff = await integration.get_pull_request_diff("1", "acme", "widgets", 1)

    assert diff == "rest-diff"
    assert rest.calls == ["get_pull_request_diff"]


async def test_write_does_not_fall_back_to_rest_on_mcp_unavailable() -> None:
    """SPEC §20.4/§20.7: writes fail closed, never silently retried
    through a second channel (which could duplicate the side effect)."""
    mcp = _FakeMCPGateway(unavailable=True)
    rest = _FakeRestFallback()
    integration = GitHubIntegration(mcp, rest)

    with pytest.raises(MCPUnavailableError):
        await integration.post_review_comment("1", "acme", "widgets", 1, "nice PR")

    assert rest.calls == []
