from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api import deps
from app.api.ws import reviews as reviews_ws_module
from app.core.exceptions import NotFoundError, UnauthorizedError


class _FakeJWTValidator:
    def __init__(self, *, valid: bool) -> None:
        self._valid = valid

    def validate(self, token: str) -> dict[str, Any]:
        if not self._valid:
            raise UnauthorizedError("invalid token")
        return {"sub": "user-1"}


class _FakeEventPublisher:
    def __init__(self, events: list[dict[str, Any]]) -> None:
        self._events = events

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError

    async def subscribe(self, topic: str) -> AsyncIterator[dict[str, Any]]:
        for event in self._events:
            yield event


def _build_app() -> FastAPI:
    app = FastAPI()
    app.include_router(reviews_ws_module.router)
    return app


def test_websocket_closes_4401_on_invalid_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        deps, "get_jwt_validator", lambda: _FakeJWTValidator(valid=False)
    )
    app = _build_app()
    # Dependency resolution (including `get_event_publisher`) happens
    # before the handler body's auth check runs, so this must be
    # overridden even though the auth-failure path never uses it.
    app.dependency_overrides[deps.get_event_publisher] = lambda: _FakeEventPublisher([])
    client = TestClient(app)

    with (
        pytest.raises(WebSocketDisconnect) as exc_info,
        client.websocket_connect(f"/ws/reviews/{uuid4()}?token=bad"),
    ):
        pass
    assert exc_info.value.code == 4401


def test_websocket_closes_4404_when_review_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        deps, "get_jwt_validator", lambda: _FakeJWTValidator(valid=True)
    )

    async def _not_found(review_id: UUID) -> UUID:
        raise NotFoundError(f"review {review_id} not found")

    monkeypatch.setattr(deps, "resolve_repository_id_for_review", _not_found)
    app = _build_app()
    app.dependency_overrides[deps.get_event_publisher] = lambda: _FakeEventPublisher([])
    client = TestClient(app)

    with (
        pytest.raises(WebSocketDisconnect) as exc_info,
        client.websocket_connect(f"/ws/reviews/{uuid4()}?token=good"),
    ):
        pass
    assert exc_info.value.code == 4404


def test_websocket_relays_published_events(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        deps, "get_jwt_validator", lambda: _FakeJWTValidator(valid=True)
    )

    async def _found(review_id: UUID) -> UUID:
        return uuid4()

    monkeypatch.setattr(deps, "resolve_repository_id_for_review", _found)
    events = [
        {"event": "progress", "stage": "security", "completed": 1, "total": 2},
        {"event": "completed", "findings_count": 3},
    ]
    app = _build_app()
    app.dependency_overrides[deps.get_event_publisher] = lambda: _FakeEventPublisher(
        events
    )
    client = TestClient(app)

    with client.websocket_connect(f"/ws/reviews/{uuid4()}?token=good") as websocket:
        first = websocket.receive_json()
        second = websocket.receive_json()

    assert first == events[0]
    assert second == events[1]
