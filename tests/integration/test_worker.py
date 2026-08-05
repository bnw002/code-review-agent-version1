from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.core.entities.repository import Repository
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.ports.llm_client import LLMClientPort, LLMResponse
from app.models.orm.user import UserORM
from app.prompts.manager import PromptManager
from app.repositories.repository_repository import SqlAlchemyRepositoryRepository
from app.repositories.review_repository import SqlAlchemyReviewRepository
from app.tools.confidence.scorer import ConfidenceScorer
from app.tools.static_analysis.layer import StaticAnalysisLayer
from app.worker import WorkerResources, run_pr_review, shutdown, startup

_LIBRARY_DIR = Path(__file__).parent.parent.parent / "app" / "prompts" / "library"


class _FakeGitHub:
    """Stands in for `resources.github_integration` — the only real
    external network boundary `run_pr_review` touches besides the LLM."""

    def __init__(self, diff: str = "+ x = 1") -> None:
        self._diff = diff
        self.posted_comments: list[tuple[str, str, str, int, str]] = []

    async def get_pull_request_diff(
        self, installation_id: str, owner: str, repo: str, pr_number: int
    ) -> str:
        return self._diff

    async def post_review_comment(
        self, installation_id: str, owner: str, repo: str, pr_number: int, body: str
    ) -> None:
        self.posted_comments.append((installation_id, owner, repo, pr_number, body))

    async def get_installation_token(self, installation_id: str) -> str:
        raise NotImplementedError

    async def list_branches(
        self, installation_id: str, owner: str, repo: str
    ) -> list[str]:
        raise NotImplementedError

    async def list_pull_requests(
        self, installation_id: str, owner: str, repo: str, *, state: str = "open"
    ) -> list[dict[str, str | int]]:
        raise NotImplementedError


class _FakeEventPublisher:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any]]] = []

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        self.published.append((topic, payload))

    def subscribe(self, topic: str) -> AsyncIterator[dict[str, Any]]:
        raise NotImplementedError


class _DiscriminatingFakeLLMClient(LLMClientPort):
    """One fake serves every call site `run_pr_review` reaches (review
    engines' finding-array requests, the ReAct planner's action requests,
    and the report's free-text summary request) by keying off content
    that's unique to the ReAct planner's own prompt template (SPEC
    §18.3's `final_answer` shape) — every other caller is happy with a
    single-finding JSON array or, for the summary, arbitrary text."""

    def __init__(self) -> None:
        self.call_count = 0

    async def complete(
        self, *, system: str, messages: list[dict[str, str]]
    ) -> LLMResponse:
        self.call_count += 1
        if "final_answer" in system:
            content = '{"final_answer": "no further action needed"}'
        else:
            content = (
                '[{"file_path": "app/foo.py", "line_start": 1, "line_end": 2, '
                '"severity": "high", "message": "a problem", '
                '"self_confidence": 0.9, "rule_id": "some-rule"}]'
            )
        return LLMResponse(
            content=content, model="fake", input_tokens=1, output_tokens=1, cost_usd=0.0
        )


class _FakeWorkerResources:
    """Duck-types `WorkerResources` (SPEC/Scaffold's composition-root
    shape) with real, cheap collaborators (DB sessionmaker against the
    same non-superuser `app_dsn` production uses, prompts, static
    analysis, confidence scoring) and fakes only at the two genuine
    external-network boundaries (LLM, GitHub) plus the fire-and-forget
    event publisher — mirroring how Epic P5/P6's repository tests
    exercise real RLS-scoped sessions rather than mocking the DB layer."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self.sessionmaker = sessionmaker
        self.static_analysis = StaticAnalysisLayer()
        self.prompts = PromptManager(_LIBRARY_DIR)
        self.confidence_scorer = ConfidenceScorer()
        self.raw_llm_client = _DiscriminatingFakeLLMClient()
        self.github_integration = _FakeGitHub()
        self.event_publisher = _FakeEventPublisher()


@pytest.fixture
async def admin_session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(get_settings().database.dsn)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with sessionmaker() as session:
        yield session
    await engine.dispose()


@pytest.fixture
def app_sessionmaker() -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(get_settings().database.app_dsn)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _seed_repository_and_review(
    session: AsyncSession, *, pull_request_number: int | None
) -> tuple[Repository, Review]:
    repository = await SqlAlchemyRepositoryRepository(session).create(
        Repository(
            id=uuid4(),
            owner="acme",
            name=f"widgets-{uuid4()}",
            default_branch="main",
            installation_id="inst-1",
            created_at=datetime.now(UTC),
        )
    )
    user_row = UserORM(email=f"actor-{uuid4()}@example.com", display_name="Actor")
    session.add(user_row)
    await session.commit()
    await session.refresh(user_row)
    review = await SqlAlchemyReviewRepository(session).create(
        Review(
            id=uuid4(),
            repository_id=repository.id,
            requested_by=user_row.id,
            target_type=ReviewTargetType.PULL_REQUEST,
            status=ReviewStatus.QUEUED,
            started_at=datetime.now(UTC),
            pull_request_number=pull_request_number,
        )
    )
    return repository, review


def test_worker_resources_constructs_without_network_access() -> None:
    """`WorkerResources.__init__` only builds lazy clients (SQLAlchemy
    engine, `redis.Redis.from_url`, `httpx.AsyncClient`) — none of them
    connect at construction time, so this exercises the entire
    composition-root wiring (SPEC §11.3) with only local dummy
    credentials (`.env`'s `changeme` placeholders), no real network."""
    resources = WorkerResources()

    assert resources.sessionmaker is not None
    assert resources.static_analysis is not None
    assert resources.prompts is not None
    assert resources.confidence_scorer is not None
    assert resources.github_integration is not None
    assert resources.event_publisher is not None


async def test_startup_stores_resources_on_ctx(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = object()
    monkeypatch.setattr("app.worker.WorkerResources", lambda: sentinel)

    ctx: dict[str, Any] = {}
    await startup(ctx)

    assert ctx["resources"] is sentinel


async def test_shutdown_closes_redis_client() -> None:
    class _FakeRedis:
        def __init__(self) -> None:
            self.closed = False

        async def aclose(self) -> None:
            self.closed = True

    class _Resources:
        def __init__(self) -> None:
            self.redis_client = _FakeRedis()

    resources = _Resources()
    await shutdown({"resources": resources})

    assert resources.redis_client.closed is True


async def test_run_pr_review_returns_early_when_review_not_found(
    app_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    ctx: dict[str, Any] = {"resources": _FakeWorkerResources(app_sessionmaker)}

    # No repository/review seeded at all — a nonexistent review_id must
    # short-circuit cleanly rather than erroring, since the arq job queue
    # can redeliver a job for a review that's since been deleted.
    await run_pr_review(ctx, review_id=str(uuid4()), repository_id=str(uuid4()))


async def test_run_pr_review_marks_repository_missing_review_as_failed(
    admin_session: AsyncSession,
    app_sessionmaker: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository, review = await _seed_repository_and_review(
        admin_session, pull_request_number=1
    )
    # Delete the repository row out from under the review to force the
    # "repository not found" branch — bypassing the FK constraint via the
    # admin connection, which a live production DB would never allow but
    # which is the only way to exercise this defensive branch at all.
    await admin_session.execute(text("SET session_replication_role = replica"))
    await admin_session.execute(
        text("DELETE FROM repository WHERE id = :id"), {"id": str(repository.id)}
    )
    await admin_session.execute(text("SET session_replication_role = DEFAULT"))
    await admin_session.commit()

    ctx: dict[str, Any] = {"resources": _FakeWorkerResources(app_sessionmaker)}
    await run_pr_review(ctx, review_id=str(review.id), repository_id=str(repository.id))

    async with app_sessionmaker() as verify_session:
        await verify_session.execute(
            text("SELECT set_config('app.current_repository_id', :rid, true)"),
            {"rid": str(repository.id)},
        )
        refreshed = await SqlAlchemyReviewRepository(verify_session).get(review.id)
        assert refreshed is not None
        assert refreshed.status == ReviewStatus.FAILED


async def test_run_pr_review_end_to_end_completes_and_posts_github_comment(
    admin_session: AsyncSession,
    app_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repository, review = await _seed_repository_and_review(
        admin_session, pull_request_number=42
    )

    fake_resources = _FakeWorkerResources(app_sessionmaker)
    ctx: dict[str, Any] = {"resources": fake_resources}

    await run_pr_review(ctx, review_id=str(review.id), repository_id=str(repository.id))

    async with app_sessionmaker() as verify_session:
        await verify_session.execute(
            text("SELECT set_config('app.current_repository_id', :rid, true)"),
            {"rid": str(repository.id)},
        )
        refreshed = await SqlAlchemyReviewRepository(verify_session).get(review.id)
        assert refreshed is not None
        assert refreshed.status == ReviewStatus.COMPLETED

    github = fake_resources.github_integration
    assert isinstance(github, _FakeGitHub)
    assert len(github.posted_comments) == 1
    installation_id, owner, repo, pr_number, body = github.posted_comments[0]
    assert (installation_id, owner, repo, pr_number) == (
        "inst-1",
        "acme",
        repository.name,
        42,
    )
    assert "finding(s)" in body

    events = fake_resources.event_publisher
    assert isinstance(events, _FakeEventPublisher)
    event_names = [payload.get("event") for _topic, payload in events.published]
    assert "completed" in event_names
