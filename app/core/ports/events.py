from collections.abc import AsyncIterator
from typing import Any, Protocol


class EventPublisherPort(Protocol):
    async def publish(self, topic: str, payload: dict[str, Any]) -> None: ...

    def subscribe(self, topic: str) -> AsyncIterator[dict[str, Any]]: ...
