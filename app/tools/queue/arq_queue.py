from typing import Any

from arq import ArqRedis

from app.core.ports.task_queue import TaskQueuePort


class ArqTaskQueue(TaskQueuePort):
    def __init__(self, pool: ArqRedis) -> None:
        self._pool = pool

    async def enqueue_job(
        self, job_name: str, *, queue_name: str, **kwargs: Any
    ) -> None:
        await self._pool.enqueue_job(job_name, _queue_name=queue_name, **kwargs)
