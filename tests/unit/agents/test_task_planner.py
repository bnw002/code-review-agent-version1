from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from app.agents.task_planner import TaskPlanner
from app.core.entities.repository_config import RepositoryConfig
from app.core.entities.review_context import ReviewContext


def _config(enabled_engines: tuple[str, ...]) -> RepositoryConfig:
    return RepositoryConfig(
        id=uuid4(),
        repository_id=uuid4(),
        version=1,
        updated_at=datetime.now(UTC),
        enabled_engines=enabled_engines,
    )


class _FakeConfigRepository:
    def __init__(
        self, config: RepositoryConfig | None, *, raises: bool = False
    ) -> None:
        self._config = config
        self._raises = raises

    async def get(self, repository_id: UUID) -> RepositoryConfig | None:
        if self._raises:
            raise RuntimeError("db unavailable")
        return self._config

    async def set_suppressions(self, *args: Any, **kwargs: Any) -> RepositoryConfig:
        raise NotImplementedError

    async def set_custom_rules(self, *args: Any, **kwargs: Any) -> RepositoryConfig:
        raise NotImplementedError

    async def set_enabled_engines(self, *args: Any, **kwargs: Any) -> RepositoryConfig:
        raise NotImplementedError

    async def set_confidence_thresholds(
        self, *args: Any, **kwargs: Any
    ) -> RepositoryConfig:
        raise NotImplementedError


def _ctx() -> ReviewContext:
    return ReviewContext(review_id=uuid4(), repository_id=uuid4(), diff="+ x = 1")


async def test_plan_filters_available_engines_by_repository_config() -> None:
    config = _config(("security", "performance"))
    planner = TaskPlanner(_FakeConfigRepository(config))

    graph = await planner.plan(_ctx(), ["security", "performance", "documentation"])

    assert [t.engine_id for t in graph.tasks] == ["security", "performance"]


async def test_plan_falls_back_to_all_available_when_no_config() -> None:
    planner = TaskPlanner(_FakeConfigRepository(None))

    graph = await planner.plan(_ctx(), ["security", "performance"])

    assert [t.engine_id for t in graph.tasks] == ["security", "performance"]


async def test_plan_falls_back_to_all_available_when_config_fetch_raises() -> None:
    planner = TaskPlanner(_FakeConfigRepository(None, raises=True))

    graph = await planner.plan(_ctx(), ["security", "documentation"])

    assert [t.engine_id for t in graph.tasks] == ["security", "documentation"]


async def test_plan_never_returns_zero_tasks_when_intersection_is_empty() -> None:
    config = _config(("some_unavailable_engine",))
    planner = TaskPlanner(_FakeConfigRepository(config))

    graph = await planner.plan(_ctx(), ["security", "performance"])

    assert len(graph.tasks) == 1
    assert graph.tasks[0].engine_id == "generic_llm"


async def test_plan_never_returns_zero_tasks_when_available_engines_is_empty() -> None:
    planner = TaskPlanner(_FakeConfigRepository(None))

    graph = await planner.plan(_ctx(), [])

    assert len(graph.tasks) == 1
    assert graph.tasks[0].engine_id == "generic_llm"
