from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import repository_config as repository_config_module
from app.core.entities.repository_config import RepositoryConfig
from app.core.entities.user import User
from app.core.entities.user_repository_role import Role, role_satisfies
from app.core.exceptions import CRAError
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.repository_config_repository import RepositoryConfigRepositoryPort
from app.main import cra_error_handler


class _FakeRepositoryConfigRepository(RepositoryConfigRepositoryPort):
    def __init__(self) -> None:
        self._configs: dict[UUID, RepositoryConfig] = {}

    def _get_or_default(self, repository_id: UUID) -> RepositoryConfig:
        return self._configs.get(
            repository_id,
            RepositoryConfig(
                id=uuid4(),
                repository_id=repository_id,
                version=1,
                updated_at=datetime.now(UTC),
            ),
        )

    async def get(self, repository_id: UUID) -> RepositoryConfig | None:
        return self._configs.get(repository_id)

    async def set_suppressions(
        self, repository_id: UUID, suppressed_rule_ids: list[str]
    ) -> RepositoryConfig:
        config = self._get_or_default(repository_id)
        updated = RepositoryConfig(
            id=config.id,
            repository_id=repository_id,
            version=config.version,
            updated_at=datetime.now(UTC),
            enabled_engines=config.enabled_engines,
            confidence_thresholds=config.confidence_thresholds,
            suppressed_rule_ids=tuple(suppressed_rule_ids),
            custom_rules=config.custom_rules,
        )
        self._configs[repository_id] = updated
        return updated

    async def set_custom_rules(
        self, repository_id: UUID, custom_rules: list[dict[str, Any]]
    ) -> RepositoryConfig:
        config = self._get_or_default(repository_id)
        updated = RepositoryConfig(
            id=config.id,
            repository_id=repository_id,
            version=config.version,
            updated_at=datetime.now(UTC),
            enabled_engines=config.enabled_engines,
            confidence_thresholds=config.confidence_thresholds,
            suppressed_rule_ids=config.suppressed_rule_ids,
            custom_rules=tuple(custom_rules),
        )
        self._configs[repository_id] = updated
        return updated

    async def set_enabled_engines(
        self, repository_id: UUID, enabled_engines: list[str]
    ) -> RepositoryConfig:
        config = self._get_or_default(repository_id)
        updated = RepositoryConfig(
            id=config.id,
            repository_id=repository_id,
            version=config.version,
            updated_at=datetime.now(UTC),
            enabled_engines=tuple(enabled_engines),
            confidence_thresholds=config.confidence_thresholds,
            suppressed_rule_ids=config.suppressed_rule_ids,
            custom_rules=config.custom_rules,
        )
        self._configs[repository_id] = updated
        return updated

    async def set_confidence_thresholds(
        self, repository_id: UUID, confidence_thresholds: dict[str, float]
    ) -> RepositoryConfig:
        config = self._get_or_default(repository_id)
        updated = RepositoryConfig(
            id=config.id,
            repository_id=repository_id,
            version=config.version,
            updated_at=datetime.now(UTC),
            enabled_engines=config.enabled_engines,
            confidence_thresholds=confidence_thresholds,
            suppressed_rule_ids=config.suppressed_rule_ids,
            custom_rules=config.custom_rules,
        )
        self._configs[repository_id] = updated
        return updated


class _FakeAuditLog(AuditLogPort):
    async def record(
        self,
        *,
        actor_id: UUID,
        event_type: str,
        repository_id: UUID | None,
        payload: dict[str, Any],
    ) -> None:
        pass


class _FakeUserRepository:
    def __init__(self, roles: dict[tuple[UUID, UUID], Role]) -> None:
        self._roles = roles

    async def user_has_role(
        self, user_id: UUID, repository_id: UUID, role: Role
    ) -> bool:
        actual = self._roles.get((user_id, repository_id))
        return actual is not None and role_satisfies(actual, role)

    async def get_or_create_by_sso_subject(
        self, *, sso_subject: str, email: str, display_name: str
    ) -> User:
        raise NotImplementedError


def _user() -> User:
    return User(
        id=uuid4(),
        email="dev@example.com",
        display_name="Dev",
        created_at=datetime.now(UTC),
        is_platform_admin=False,
    )


def _build_app(
    *,
    current_user: User,
    roles: dict[tuple[UUID, UUID], Role],
    config_repository: _FakeRepositoryConfigRepository,
) -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(CRAError, cra_error_handler)  # type: ignore[arg-type]
    app.include_router(repository_config_module.router, prefix="/api/v1")

    app.dependency_overrides[deps.get_current_user] = lambda: current_user
    app.dependency_overrides[deps.get_user_repository] = lambda: _FakeUserRepository(
        roles
    )
    app.dependency_overrides[deps.get_audit_log] = lambda: _FakeAuditLog()
    app.dependency_overrides[deps.get_repository_config_repository] = (
        lambda: config_repository
    )
    return app


def test_get_config_for_unconfigured_repository_returns_empty_defaults() -> None:
    user = _user()
    repository_id = uuid4()
    app = _build_app(
        current_user=user, roles={}, config_repository=_FakeRepositoryConfigRepository()
    )
    client = TestClient(app)

    response = client.get(f"/api/v1/repositories/{repository_id}/config")

    assert response.status_code == 200
    assert response.json() == {
        "enabled_engines": [],
        "confidence_thresholds": {},
        "suppressions": [],
        "custom_rules": [],
    }


def test_admin_can_put_config_and_it_round_trips_on_get() -> None:
    user = _user()
    repository_id = uuid4()
    app = _build_app(
        current_user=user,
        roles={(user.id, repository_id): Role.ADMIN},
        config_repository=_FakeRepositoryConfigRepository(),
    )
    client = TestClient(app)

    put_response = client.put(
        f"/api/v1/repositories/{repository_id}/config",
        json={
            "enabled_engines": ["security"],
            "confidence_thresholds": {"security": 0.6},
            "suppressions": ["S105"],
            "custom_rules": [
                {"id": "no-print", "pattern": "print(", "severity": "low"}
            ],
        },
    )
    get_response = client.get(f"/api/v1/repositories/{repository_id}/config")

    assert put_response.status_code == 200
    assert put_response.json() == get_response.json()
    assert get_response.json()["enabled_engines"] == ["security"]
    assert get_response.json()["custom_rules"] == [
        {"id": "no-print", "pattern": "print(", "severity": "low"}
    ]


def test_put_without_admin_role_returns_403() -> None:
    user = _user()
    repository_id = uuid4()
    config_repository = _FakeRepositoryConfigRepository()
    app = _build_app(
        current_user=user,
        roles={(user.id, repository_id): Role.REVIEWER},
        config_repository=config_repository,
    )
    client = TestClient(app)

    response = client.put(
        f"/api/v1/repositories/{repository_id}/config",
        json={"enabled_engines": ["security"]},
    )

    assert response.status_code == 403
    assert _config_untouched(config_repository, repository_id)


def _config_untouched(
    config_repository: _FakeRepositoryConfigRepository, repository_id: UUID
) -> bool:
    return repository_id not in config_repository._configs
