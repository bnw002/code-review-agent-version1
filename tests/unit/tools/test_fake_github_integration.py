from app.tools.github.fake_integration import FakeGitHubIntegration


async def test_list_branches_returns_a_fixed_nonempty_set() -> None:
    integration = FakeGitHubIntegration()

    branches = await integration.list_branches("inst-1", "acme", "widgets")

    assert branches == ["main", "develop", "feature/rate-limiter"]


async def test_list_pull_requests_spreads_across_different_branches() -> None:
    """The whole point of this fixture is to let the UI's branch filter
    actually do something locally — a dataset where every PR sits on the
    same branch wouldn't exercise that at all."""
    integration = FakeGitHubIntegration()

    prs = await integration.list_pull_requests("inst-1", "acme", "widgets")

    branches = {pr["branch"] for pr in prs}
    assert len(prs) >= 2
    assert len(branches) >= 2


async def test_list_pull_requests_returns_empty_for_non_open_state() -> None:
    integration = FakeGitHubIntegration()

    prs = await integration.list_pull_requests(
        "inst-1", "acme", "widgets", state="closed"
    )

    assert prs == []


async def test_get_pull_request_diff_matches_a_listed_pr_number() -> None:
    integration = FakeGitHubIntegration()
    prs = await integration.list_pull_requests("inst-1", "acme", "widgets")

    diff = await integration.get_pull_request_diff(
        "inst-1", "acme", "widgets", int(prs[0]["number"])
    )

    assert "diff --git" in diff


async def test_get_pull_request_diff_falls_back_for_an_unknown_pr_number() -> None:
    integration = FakeGitHubIntegration()

    diff = await integration.get_pull_request_diff("inst-1", "acme", "widgets", 999999)

    assert "999999" in diff


async def test_get_installation_token_and_post_review_comment_do_not_raise() -> None:
    integration = FakeGitHubIntegration()

    token = await integration.get_installation_token("inst-1")
    await integration.post_review_comment("inst-1", "acme", "widgets", 501, "nice PR")

    assert token