from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import settings as settings_module
from app.core.entities.user import User
from app.core.exceptions import CRAError
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.settings_repository import SettingsRepositoryPort
from app.main import cra_error_handler


class _FakeSettingsRepository(SettingsRepositoryPort):
    def __init__(self) -> None:
        self._stored: dict[str, Any] = {}

    async def get_global(self) -> dict[str, Any]:
        return dict(self._stored)

    async def set_global(self, values: dict[str, Any]) -> dict[str, Any]:
        self._stored.update(values)
        return dict(self._stored)


class _FakeAuditLog(AuditLogPort):
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    async def record(
        self,
        *,
        actor_id: Any,
        event_type: str,
        repository_id: Any,
        payload: dict[str, Any],
    ) -> None:
        self.records.append({"actor_id": actor_id, "event_type": event_type})


def _user(is_platform_admin: bool) -> User:
    return User(
        id=uuid4(),
        email="dev@example.com",
        display_name="Dev",
        created_at=datetime.now(UTC),
        is_platform_admin=is_platform_admin,
    )


def _build_app(
    *, current_user: User, settings_repository: _FakeSettingsRepository
) -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(settings_module.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_current_user] = lambda: current_user
    app.dependency_overrides[deps.get_settings_repository] = lambda: settings_repository
    app.dependency_overrides[deps.get_audit_log] = lambda: _FakeAuditLog()
    return app


def test_get_global_settings_falls_back_to_config_defaults_when_unset() -> None:
    app = _build_app(
        current_user=_user(False), settings_repository=_FakeSettingsRepository()
    )
    client = TestClient(app)

    response = client.get("/api/v1/settings")

    assert response.status_code == 200
    body = response.json()
    assert body["llm"]["provider"] == "openai-compatible"
    assert body["notifications_enabled"] is True
    assert "connected" in body["github"]


def test_platform_admin_can_update_settings_and_it_round_trips() -> None:
    app = _build_app(
        current_user=_user(True), settings_repository=_FakeSettingsRepository()
    )
    client = TestClient(app)

    put_response = client.put(
        "/api/v1/settings",
        json={
            "llm_provider": "anthropic",
            "llm_model": "claude",
            "notifications_enabled": False,
        },
    )
    get_response = client.get("/api/v1/settings")

    assert put_response.status_code == 200
    assert put_response.json()["llm"] == {"provider": "anthropic", "model": "claude"}
    assert put_response.json()["notifications_enabled"] is False
    assert get_response.json() == put_response.json()


def test_non_admin_cannot_update_settings() -> None:
    app = _build_app(
        current_user=_user(False), settings_repository=_FakeSettingsRepository()
    )
    client = TestClient(app)

    response = client.put("/api/v1/settings", json={"llm_provider": "anthropic"})

    assert response.status_code == 403
