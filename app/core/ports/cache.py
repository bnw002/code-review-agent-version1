from typing import Protocol


class EmbeddingCachePort(Protocol):
    async def get(self, key: str) -> list[float] | None: ...

    async def set(self, key: str, value: list[float]) -> None: ...
