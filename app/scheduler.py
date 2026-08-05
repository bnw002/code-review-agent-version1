"""arq cron entrypoint (SPEC §7.3.1/§7.4) — replaces the Phase-1
keep-alive placeholder (`while True: time.sleep(3600)`) with a genuine
arq cron `Worker` process, per CRA-P8-04's instruction to wire real
entrypoints (not a bare sleep loop) with observability around them.

Scope note: SPEC's FR-AN-13 ("scheduled repository scans") names this
process as the eventual owner of periodic full-repository review scans
— that business logic was never built in any prior epic (traced via
`tests/integration/test_scheduler.py`, which doesn't exist, and this
file's own unbroken placeholder history). Building it is a product-
feature gap belonging to an earlier epic's scope, not this deployment-
hardening one; recorded here rather than silently left unmentioned.
`heartbeat` below is the one real, minimal cron job needed to prove this
is a genuine, observable arq cron worker rather than a second keep-alive
placeholder wearing arq's clothes — not a stand-in for FR-AN-13 itself.
"""

from typing import Any

from arq import cron, run_worker
from arq.connections import RedisSettings
from arq.cron import CronJob
from arq.typing import WorkerSettingsBase

from app.config.settings import get_settings
from app.observability import setup_observability


async def heartbeat(ctx: dict[str, Any]) -> None:
    print("scheduler heartbeat: alive")


class SchedulerSettings(WorkerSettingsBase):
    # Same nominal-inheritance / staticmethod-free-function rationale as
    # app/worker.py's WorkerSettings — arq reads these as plain class
    # attributes, not methods, evaluated at class-body/import time.
    functions: list[Any] = []
    cron_jobs: list[CronJob] = [cron(heartbeat, minute=set(range(0, 60, 5)))]
    redis_settings = RedisSettings.from_dsn(get_settings().redis.dsn)


if __name__ == "__main__":
    # See app/worker.py's matching comment: setup_observability
    # (CRA-P8-04) binds a real metrics port, so it belongs here — only
    # when this module is the actual running process — not at module
    # level, where any import (including a future test) would trigger it.
    setup_observability(
        service_name="cra-scheduler",
        logging_settings=get_settings().logging,
        metrics_port=9092,
    )
    run_worker(SchedulerSettings)
