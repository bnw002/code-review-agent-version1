"""Manual-testing helper — NOT part of the product, NOT for production
use. Same spirit as `dev-jwks`/`scripts/dev_login.py` standing in for a
real OIDC identity provider: there is no real GitHub App installed
anywhere in this environment (`.env`'s `CRA_GITHUB__APP_ID`/`PRIVATE_KEY`
are literal `changeme` placeholders), so the real `GitHubIntegration`
(MCP-primary, REST-fallback) has nothing to talk to — every branch/PR
call fails and degrades to an empty list by design
(app/api/v1/repositories.py's deliberate fail-open behavior for GitHub
hiccups). That's correct behavior for a real outage, but it also means
there is no way to click through the repository selector's branch/PR
flow locally without it.

This class returns a small, fixed, synthetic dataset instead of ever
touching the network, so the UI has real (if fake) branches and PRs to
select — deliberately spread across different branches so selecting one
visibly changes the "Open pull requests" list, and a real unified diff
for each PR number so the Review Results screen's Code panel has
something to render too.

Wired in only when `CRA_GITHUB__USE_FAKE_INTEGRATION=true`
(app/main.py's `lifespan`) — never the default, never present in
`docker-compose.prod.yml`.
"""

_BRANCHES = ["main", "develop", "feature/rate-limiter"]

_PULL_REQUESTS: list[dict[str, str | int]] = [
    {
        "number": 501,
        "title": "Add exponential backoff to retry logic",
        "author": "alice",
        "branch": "feature/rate-limiter",
    },
    {
        "number": 502,
        "title": "Fix typo in README",
        "author": "bob",
        "branch": "main",
    },
    {
        "number": 503,
        "title": "Refactor stats service for readability",
        "author": "carol",
        "branch": "develop",
    },
]

_DIFFS: dict[int, str] = {
    501: (
        "diff --git a/app/utils/retry.py b/app/utils/retry.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/app/utils/retry.py\n"
        "+++ b/app/utils/retry.py\n"
        "@@ -10,3 +10,6 @@\n"
        " def with_retry(max_attempts=3):\n"
        "     ...\n"
        "-    delay = 1\n"
        "+    delay = min(2 ** attempt, 30)\n"
        "+    # exponential backoff, capped at 30s\n"
    ),
    502: (
        "diff --git a/README.md b/README.md\n"
        "index 3333333..4444444 100644\n"
        "--- a/README.md\n"
        "+++ b/README.md\n"
        "@@ -1,3 +1,3 @@\n"
        " # Code Review Agent (CRA)\n"
        "-AI sytsem that reviews GitHub Pull Requests\n"
        "+AI system that reviews GitHub Pull Requests\n"
    ),
    503: (
        "diff --git a/app/services/stats_service.py b/app/services/stats_service.py\n"
        "index 5555555..6666666 100644\n"
        "--- a/app/services/stats_service.py\n"
        "+++ b/app/services/stats_service.py\n"
        "@@ -20,4 +20,6 @@\n"
        " class StatsService:\n"
        "-    def compute(self, r): return {'x': r}\n"
        "+    def compute(self, repository_id):\n"
        "+        return self._summarize(repository_id)\n"
    ),
}


class FakeGitHubIntegration:
    """Implements `GitHubIntegrationPort` structurally (see that module's
    `Protocol`) — no inheritance needed, matching how the real
    `GitHubIntegration`/`GithubRestClient` are already only checked
    structurally throughout this codebase."""

    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        fallback = f"diff --git a/UNKNOWN b/UNKNOWN\n(no fixture for PR #{pr_number})\n"
        return _DIFFS.get(pr_number, fallback)

    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None:
        # No-op — there is no real PR to comment on.
        return None

    async def get_installation_token(self, installation_id: str) -> str:
        return "fake-dev-token"

    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]:
        return list(_BRANCHES)

    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]:
        if state != "open":
            return []
        return [dict(pr) for pr in _PULL_REQUESTS]