import httpx

from app.core.exceptions import LLMRateLimitError, LLMServiceError, LLMTimeoutError
from app.core.ports.llm_client import EmbeddingClientPort, LLMClientPort, LLMResponse
from app.utils.retry import CircuitBreaker


class OpenAICompatibleClient(LLMClientPort, EmbeddingClientPort):
    """Provider-agnostic client for any OpenAI-compatible chat-completions
    API (SPEC Assumption A-05). Primary/fallback model switching is
    custom (not `with_retry`'s same-call retry loop) since a fallback
    call targets a different model, not a repeat of the same call; only
    the circuit breaker is shared with the rest of the retry
    infrastructure (SPEC §20.4/§20.6)."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        primary_model: str,
        fallback_model: str,
        pricing_usd_per_1k_tokens: dict[str, tuple[float, float]],
        embedding_model: str = "",
        max_retries: int = 3,
        timeout_s: float = 60.0,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_s,
        )
        self._primary_model = primary_model
        self._fallback_model = fallback_model
        self._embedding_model = embedding_model
        self._pricing = pricing_usd_per_1k_tokens
        self._max_retries = max_retries
        self._breaker = CircuitBreaker()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            response = await self._client.post(
                "/embeddings", json={"model": self._embedding_model, "input": texts}
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(str(exc)) from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise LLMRateLimitError(str(exc)) from exc
            raise LLMServiceError(str(exc)) from exc
        except httpx.HTTPError as exc:
            raise LLMServiceError(str(exc)) from exc

        data = response.json()
        return [item["embedding"] for item in data["data"]]

    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        if self._breaker.is_open:
            return await self._call(self._fallback_model, system, messages, True)

        last_exc: LLMServiceError | None = None
        for _ in range(self._max_retries):
            try:
                response = await self._call(
                    self._primary_model, system, messages, False
                )
            except LLMServiceError as exc:
                last_exc = exc
                self._breaker.record_failure()
            else:
                self._breaker.record_success()
                return response

        assert last_exc is not None
        return await self._call(self._fallback_model, system, messages, True)

    async def _call(
        self,
        model: str,
        system: str,
        messages: list[dict[str, str]],
        used_fallback: bool,
    ) -> LLMResponse:
        full_messages = [{"role": "system", "content": system}, *messages]
        try:
            response = await self._client.post(
                "/chat/completions", json={"model": model, "messages": full_messages}
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(str(exc)) from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise LLMRateLimitError(str(exc)) from exc
            raise LLMServiceError(str(exc)) from exc
        except httpx.HTTPError as exc:
            raise LLMServiceError(str(exc)) from exc

        data = response.json()
        content: str = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        input_tokens = int(usage.get("prompt_tokens", 0))
        output_tokens = int(usage.get("completion_tokens", 0))
        input_price, output_price = self._pricing.get(model, (0.0, 0.0))
        cost_usd = (input_tokens / 1000) * input_price + (
            output_tokens / 1000
        ) * output_price

        return LLMResponse(
            content=content,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            used_fallback=used_fallback,
        )
