import hashlib

from app.core.ports.cache import EmbeddingCachePort
from app.core.ports.llm_client import EmbeddingClientPort


class CachedEmbeddingService(EmbeddingClientPort):
    """Decorator over any `EmbeddingClientPort` — caches by content hash
    so identical text is never re-embedded (SPEC §22.4 cost control,
    Plan `CRA-P5-01` acceptance check). Implements `EmbeddingClientPort`
    itself (same `.embed()` shape) rather than introducing a separate
    `EmbeddingServicePort`, so it's usable anywhere a plain embedding
    client is — no caller needs to know caching is happening."""

    def __init__(
        self, embedding_client: EmbeddingClientPort, cache: EmbeddingCachePort
    ) -> None:
        self._client = embedding_client
        self._cache = cache

    async def embed(self, texts: list[str]) -> list[list[float]]:
        results: list[list[float] | None] = [None] * len(texts)
        misses: list[tuple[int, str]] = []
        for i, text in enumerate(texts):
            cached = await self._cache.get(self._cache_key(text))
            if cached is None:
                misses.append((i, text))
            else:
                results[i] = cached

        if misses:
            fresh = await self._client.embed([text for _, text in misses])
            for (i, text), vector in zip(misses, fresh, strict=True):
                results[i] = vector
                await self._cache.set(self._cache_key(text), vector)

        return [vector for vector in results if vector is not None]

    @staticmethod
    def _cache_key(text: str) -> str:
        return f"embed:{hashlib.sha256(text.encode()).hexdigest()}"
