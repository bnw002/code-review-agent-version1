from typing import Any

from app.scheduler import SchedulerSettings, heartbeat


async def test_heartbeat_runs_without_error() -> None:
    ctx: dict[str, Any] = {}
    await heartbeat(ctx)  # must not raise


def test_scheduler_settings_has_no_on_demand_functions() -> None:
    # This process type only runs cron jobs (SPEC §7.3.1) — anything in
    # `functions` would be reachable via `enqueue_job`, which nothing in
    # this codebase should ever do against the scheduler's queue.
    assert SchedulerSettings.functions == []


def test_scheduler_settings_registers_exactly_one_cron_job() -> None:
    assert len(SchedulerSettings.cron_jobs) == 1
    assert SchedulerSettings.cron_jobs[0].name == "cron:heartbeat"


def test_scheduler_settings_redis_settings_configured() -> None:
    assert SchedulerSettings.redis_settings is not None
