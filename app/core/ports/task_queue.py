from typing import Any, Protocol


class TaskQueuePort(Protocol):
    async def enqueue_job(
        self, job_name: str, *, queue_name: str, **kwargs: Any
    ) -> None: ...
