import time
from typing import Any

import httpx
import jwt

from app.core.exceptions import (
    GitHubAuthError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubServiceError,
)
from app.core.ports.github_rest_client import GitHubRESTClientPort
from app.utils.retry import with_retry


class GithubRestClient(GitHubRESTClientPort):
    """Direct GitHub REST fallback (SPEC §11.3), used only when MCP is
    unavailable. Unlike MCPGateway (which delegates App authentication to
    the MCP server), this class must mint its own installation tokens —
    there's no MCP server to ask when this path is the one being used —
    so it holds the GitHub App's own credentials (app_id/private_key)
    rather than a single pre-minted token."""

    def __init__(self, *, base_url: str, app_id: str, private_key: str) -> None:
        self._app_id = app_id
        self._private_key = private_key
        self._client = httpx.AsyncClient(base_url=base_url, timeout=20.0)

    def _sign_app_jwt(self) -> str:
        now = int(time.time())
        return jwt.encode(
            {"iat": now - 60, "exp": now + 540, "iss": self._app_id},
            self._private_key,
            algorithm="RS256",
        )

    def _raise_for_response(self, response: httpx.Response) -> None:
        if response.status_code == 401:
            raise GitHubAuthError(response.text)
        if response.status_code == 404:
            raise GitHubNotFoundError(response.text)
        if response.status_code == 429 or response.status_code == 403:
            retry_after = response.headers.get("Retry-After")
            raise GitHubRateLimitError(f"rate limited, retry_after={retry_after}")
        response.raise_for_status()

    async def get_installation_token(self, installation_id: str) -> str:
        try:
            response = await self._client.post(
                f"/app/installations/{installation_id}/access_tokens",
                headers={"Authorization": f"Bearer {self._sign_app_jwt()}"},
            )
            self._raise_for_response(response)
        except httpx.HTTPError as exc:
            raise GitHubServiceError(str(exc)) from exc
        token: str = response.json()["token"]
        return token

    @with_retry(max_attempts=3, retryable=(GitHubServiceError,))
    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        token = await self.get_installation_token(installation_id)
        try:
            response = await self._client.get(
                f"/repos/{owner}/{repo}/pulls/{pr_number}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github.v3.diff",
                },
            )
            self._raise_for_response(response)
        except httpx.HTTPError as exc:
            raise GitHubServiceError(str(exc)) from exc
        return response.text

    @with_retry(max_attempts=3, retryable=(GitHubServiceError,))
    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None:
        token = await self.get_installation_token(installation_id)
        try:
            response = await self._client.post(
                f"/repos/{owner}/{repo}/issues/{pr_number}/comments",
                headers={"Authorization": f"Bearer {token}"},
                json={"body": body},
            )
            self._raise_for_response(response)
        except httpx.HTTPError as exc:
            raise GitHubServiceError(str(exc)) from exc

    @with_retry(max_attempts=3, retryable=(GitHubServiceError,))
    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]:
        token = await self.get_installation_token(installation_id)
        try:
            response = await self._client.get(
                f"/repos/{owner}/{repo}/branches",
                headers={"Authorization": f"Bearer {token}"},
            )
            self._raise_for_response(response)
        except httpx.HTTPError as exc:
            raise GitHubServiceError(str(exc)) from exc
        branches: list[dict[str, Any]] = response.json()
        return [b["name"] for b in branches]

    @with_retry(max_attempts=3, retryable=(GitHubServiceError,))
    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]:
        token = await self.get_installation_token(installation_id)
        try:
            response = await self._client.get(
                f"/repos/{owner}/{repo}/pulls",
                headers={"Authorization": f"Bearer {token}"},
                params={"state": state},
            )
            self._raise_for_response(response)
        except httpx.HTTPError as exc:
            raise GitHubServiceError(str(exc)) from exc
        prs: list[dict[str, Any]] = response.json()
        # `author`/`branch` were previously dropped here entirely — the
        # caller (`app/api/v1/repositories.py::list_pull_requests`)
        # unconditionally reads `pr["author"]`, so every call on this
        # fallback path (MCP unavailable) was one `KeyError` away from a
        # 500. GitHub's PR payload carries both under nested objects:
        # `user.login` for the author, `head.ref` for the branch a PR
        # would review (used to power the branch-filtered PR list in the
        # UI's repository selector).
        return [
            {
                "number": pr["number"],
                "title": pr["title"],
                "author": pr["user"]["login"],
                "branch": pr["head"]["ref"],
            }
            for pr in prs
        ]
