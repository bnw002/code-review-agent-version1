from app.memory.embedding import CachedEmbeddingService


class _FakeEmbeddingClient:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        return [[float(len(text))] for text in texts]


class _FakeCache:
    def __init__(self) -> None:
        self._store: dict[str, list[float]] = {}

    async def get(self, key: str) -> list[float] | None:
        return self._store.get(key)

    async def set(self, key: str, value: list[float]) -> None:
        self._store[key] = value


async def test_identical_text_is_embedded_only_once() -> None:
    client = _FakeEmbeddingClient()
    service = CachedEmbeddingService(client, _FakeCache())

    first = await service.embed(["hello"])
    second = await service.embed(["hello"])

    assert first == second == [[5.0]]
    assert client.calls == [["hello"]]  # second call was a pure cache hit


async def test_mixed_cache_hit_and_miss_only_embeds_the_miss() -> None:
    client = _FakeEmbeddingClient()
    service = CachedEmbeddingService(client, _FakeCache())

    await service.embed(["cached"])
    client.calls.clear()

    results = await service.embed(["cached", "new-text"])

    assert results == [[6.0], [8.0]]
    assert client.calls == [["new-text"]]
