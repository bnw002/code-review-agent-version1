import json
from collections.abc import AsyncIterator
from typing import Any

import redis.asyncio as redis

from app.core.ports.events import EventPublisherPort


class RedisEventPublisher(EventPublisherPort):
    """Fans out review-progress events via Redis pub/sub (SPEC §17.7) —
    lets every WebSocket connection subscribed to the same review_id
    receive updates regardless of which API replica accepted it."""

    def __init__(self, redis_client: redis.Redis) -> None:
        self._redis = redis_client

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        await self._redis.publish(topic, json.dumps(payload))

    async def subscribe(self, topic: str) -> AsyncIterator[dict[str, Any]]:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(topic)
        try:
            async for message in pubsub.listen():
                if message["type"] != "message":
                    continue
                yield json.loads(message["data"])
        finally:
            await pubsub.unsubscribe(topic)
