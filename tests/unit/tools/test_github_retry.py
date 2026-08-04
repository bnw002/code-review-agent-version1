import httpx
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.exceptions import GitHubRateLimitError, GitHubServiceError
from app.tools.github.rest_client import GithubRestClient

# A throwaway RSA key generated once for these tests — GitHub App JWT
# signing (RS256) needs a real private key, not a placeholder string.
_rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_TEST_PRIVATE_KEY = _rsa_key.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.NoEncryption(),
).decode()


def _client() -> GithubRestClient:
    return GithubRestClient(
        base_url="https://api.github.test",
        app_id="app-1",
        private_key=_TEST_PRIVATE_KEY,
    )


@respx.mock
async def test_transient_5xx_retried_up_to_3_times_then_raises() -> None:
    respx.post("https://api.github.test/app/installations/inst-1/access_tokens").mock(
        return_value=httpx.Response(200, json={"token": "ghs_test"})
    )
    route = respx.get("https://api.github.test/repos/acme/widgets/pulls/1").mock(
        return_value=httpx.Response(500, text="internal error")
    )

    try:
        await _client().get_pull_request_diff("inst-1", "acme", "widgets", 1)
        raised = False
    except GitHubServiceError:
        raised = True

    assert raised
    assert route.call_count == 3


@respx.mock
async def test_succeeds_after_one_transient_failure() -> None:
    respx.post("https://api.github.test/app/installations/inst-1/access_tokens").mock(
        return_value=httpx.Response(200, json={"token": "ghs_test"})
    )
    respx.get("https://api.github.test/repos/acme/widgets/pulls/1").mock(
        side_effect=[
            httpx.Response(500, text="internal error"),
            httpx.Response(200, text="+ x = 1", headers={"Content-Type": "text/plain"}),
        ]
    )

    diff = await _client().get_pull_request_diff("inst-1", "acme", "widgets", 1)

    assert diff == "+ x = 1"


@respx.mock
async def test_rate_limit_raises_github_rate_limit_error() -> None:
    respx.post("https://api.github.test/app/installations/inst-1/access_tokens").mock(
        return_value=httpx.Response(200, json={"token": "ghs_test"})
    )
    respx.get("https://api.github.test/repos/acme/widgets/branches").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "30"})
    )

    try:
        await _client().list_branches("inst-1", "acme", "widgets")
        raised = False
    except GitHubRateLimitError:
        raised = True

    assert raised
