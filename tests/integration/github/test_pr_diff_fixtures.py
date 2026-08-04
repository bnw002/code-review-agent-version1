"""VCR-style contract tests against recorded GitHub API fixtures — zero
live network calls (TEST-03). respx intercepts httpx at the transport
layer, so any accidental real request would fail loudly (respx raises if
a request doesn't match a registered route), rather than silently hitting
the network."""

import httpx
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.tools.github.rest_client import GithubRestClient

_rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_TEST_PRIVATE_KEY = _rsa_key.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.NoEncryption(),
).decode()

_FIXTURE_DIFF = (
    "diff --git a/app/main.py b/app/main.py\n"
    "index 1111111..2222222 100644\n"
    "--- a/app/main.py\n"
    "+++ b/app/main.py\n"
    "@@ -1,1 +1,2 @@\n"
    " from fastapi import FastAPI\n"
    "+# a comment\n"
)


def _client() -> GithubRestClient:
    return GithubRestClient(
        base_url="https://api.github.com",
        app_id="12345",
        private_key=_TEST_PRIVATE_KEY,
    )


@respx.mock
async def test_get_pull_request_diff_against_recorded_fixture() -> None:
    respx.post("https://api.github.com/app/installations/999/access_tokens").mock(
        return_value=httpx.Response(200, json={"token": "ghs_fixture_token"})
    )
    respx.get("https://api.github.com/repos/acme/widgets/pulls/42").mock(
        return_value=httpx.Response(200, text=_FIXTURE_DIFF)
    )

    diff = await _client().get_pull_request_diff("999", "acme", "widgets", 42)

    assert diff == _FIXTURE_DIFF


@respx.mock
async def test_list_branches_against_recorded_fixture() -> None:
    respx.post("https://api.github.com/app/installations/999/access_tokens").mock(
        return_value=httpx.Response(200, json={"token": "ghs_fixture_token"})
    )
    respx.get("https://api.github.com/repos/acme/widgets/branches").mock(
        return_value=httpx.Response(200, json=[{"name": "main"}, {"name": "develop"}])
    )

    branches = await _client().list_branches("999", "acme", "widgets")

    assert branches == ["main", "develop"]
