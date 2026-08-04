from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class LLMResponse:
    content: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    # Set by the client itself when it had to use the fallback model —
    # not inferred later by comparing `model` against a private attribute
    # of the client (a known-imprecise pattern the reference implementation
    # explicitly flagged as a "v1.1 refinement" it never got to).
    used_fallback: bool = False


class LLMClientPort(Protocol):
    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse: ...


class EmbeddingClientPort(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
