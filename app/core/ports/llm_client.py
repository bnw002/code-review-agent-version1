from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class LLMResponse:
    content: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


class LLMClientPort(Protocol):
    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse: ...


class EmbeddingClientPort(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
