from typing import Protocol


class GitHubIntegrationPort(Protocol):
    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str: ...

    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None: ...

    async def get_installation_token(self, installation_id: str) -> str: ...

    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]: ...

    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]: ...
