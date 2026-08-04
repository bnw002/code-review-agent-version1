from app.core.exceptions import MCPUnavailableError
from app.core.ports.github_integration import GitHubIntegrationPort
from app.core.ports.github_rest_client import GitHubRESTClientPort
from app.core.ports.mcp_gateway import MCPGatewayPort


class GitHubIntegration(GitHubIntegrationPort):
    """MCP-primary, REST-fallback GitHub operations (SPEC §11.3). Reads
    fall back to direct REST only when MCP signals unavailability; writes
    never fall back (SPEC §20.4/§20.7 — fail closed on the write path,
    since a write silently retried through a second channel risks
    duplicate side effects)."""

    def __init__(
        self, mcp: MCPGatewayPort, rest_fallback: GitHubRESTClientPort
    ) -> None:
        self._mcp = mcp
        self._rest_fallback = rest_fallback

    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        try:
            result = await self._mcp.call(
                "get_pull_request_diff",
                installation_id=installation_id,
                owner=owner,
                repo=repo,
                pr_number=pr_number,
            )
            return str(result["diff"])
        except MCPUnavailableError:
            return await self._rest_fallback.get_pull_request_diff(
                installation_id, owner, repo, pr_number
            )

    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None:
        # Write — no REST fallback on MCPUnavailableError, propagates.
        await self._mcp.call(
            "post_review_comment",
            installation_id=installation_id,
            owner=owner,
            repo=repo,
            pr_number=pr_number,
            body=body,
        )

    async def get_installation_token(self, installation_id: str) -> str:
        try:
            result = await self._mcp.call(
                "get_installation_token", installation_id=installation_id
            )
            return str(result["token"])
        except MCPUnavailableError:
            return await self._rest_fallback.get_installation_token(installation_id)

    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]:
        try:
            result = await self._mcp.call(
                "list_branches", installation_id=installation_id, owner=owner, repo=repo
            )
            return [str(b) for b in result["branches"]]
        except MCPUnavailableError:
            return await self._rest_fallback.list_branches(installation_id, owner, repo)

    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]:
        try:
            result = await self._mcp.call(
                "list_pull_requests",
                installation_id=installation_id,
                owner=owner,
                repo=repo,
                state=state,
            )
            prs: list[dict[str, str | int]] = result["pull_requests"]
            return prs
        except MCPUnavailableError:
            return await self._rest_fallback.list_pull_requests(
                installation_id, owner, repo, state=state
            )
