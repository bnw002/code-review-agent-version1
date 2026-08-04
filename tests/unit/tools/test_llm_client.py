import httpx
import respx

from app.tools.llm.openai_compatible_client import OpenAICompatibleClient


def _make_client(max_retries: int = 3) -> OpenAICompatibleClient:
    return OpenAICompatibleClient(
        base_url="https://llm.test/v1",
        api_key="test-key",
        primary_model="primary-model",
        fallback_model="fallback-model",
        pricing_usd_per_1k_tokens={
            "primary-model": (0.01, 0.02),
            "fallback-model": (0.005, 0.01),
        },
        max_retries=max_retries,
    )


def _completion_response(model: str, content: str = "ok") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50},
        },
    )


@respx.mock
async def test_complete_uses_primary_model_and_computes_cost() -> None:
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=_completion_response("primary-model")
    )
    client = _make_client()

    response = await client.complete(
        system="sys", messages=[{"role": "user", "content": "hi"}]
    )

    assert response.model == "primary-model"
    assert response.used_fallback is False
    # 100 input tokens * 0.01/1k + 50 output tokens * 0.02/1k = 0.001 + 0.001
    assert response.cost_usd == 0.002


@respx.mock
async def test_falls_back_to_fallback_model_after_exhausting_retries() -> None:
    route = respx.post("https://llm.test/v1/chat/completions")
    route.side_effect = [
        httpx.Response(500),
        httpx.Response(500),
        httpx.Response(500),
        _completion_response("fallback-model"),
    ]
    client = _make_client(max_retries=3)

    response = await client.complete(
        system="sys", messages=[{"role": "user", "content": "hi"}]
    )

    assert response.model == "fallback-model"
    assert response.used_fallback is True
    assert route.call_count == 4  # 3 failed primary attempts + 1 fallback call


@respx.mock
async def test_circuit_breaker_opens_after_five_failures_then_skips_primary() -> None:
    route = respx.post("https://llm.test/v1/chat/completions")
    # max_retries=1: each complete() call makes exactly 2 requests while
    # the breaker is closed — one failing primary attempt, then one
    # fallback attempt — and respx serves side_effect responses strictly
    # in call order (it doesn't know "primary" from "fallback"), so the
    # sequence must alternate failure/success per call.
    per_call = [httpx.Response(500), _completion_response("fallback-model")]
    route.side_effect = per_call * 5 + [_completion_response("fallback-model")]
    client = _make_client(max_retries=1)

    for _ in range(5):
        response = await client.complete(
            system="sys", messages=[{"role": "user", "content": "hi"}]
        )
        assert response.used_fallback is True

    assert client._breaker.is_open

    calls_before = route.call_count
    response = await client.complete(
        system="sys", messages=[{"role": "user", "content": "hi"}]
    )
    assert response.used_fallback is True
    # Breaker open: complete() calls the fallback directly, no primary
    # attempt at all — exactly one more request, not another retry burst.
    assert route.call_count == calls_before + 1
