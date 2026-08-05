from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from app.core.entities.finding import Finding, FindingCategory, FindingSeverity
from app.core.entities.repository_config import RepositoryConfig
from app.core.ports.repository_config_repository import RepositoryConfigRepositoryPort
from app.tools.rules.engine import RulesEngine


def _finding(rule_id: str | None) -> Finding:
    return Finding(
        id=uuid4(),
        review_id=uuid4(),
        category=FindingCategory.SECURITY,
        severity=FindingSeverity.HIGH,
        file_path="app/foo.py",
        line_start=1,
        line_end=2,
        message="a problem",
        confidence_score=0.9,
        created_at=datetime.now(UTC),
        rule_id=rule_id,
    )


class _FakeConfigRepository(RepositoryConfigRepositoryPort):
    def __init__(self, config: RepositoryConfig | None) -> None:
        self._config = config

    async def get(self, repository_id: UUID) -> RepositoryConfig | None:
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


def _config(suppressed: tuple[str, ...]) -> RepositoryConfig:
    return RepositoryConfig(
        id=uuid4(),
        repository_id=uuid4(),
        version=1,
        updated_at=datetime.now(UTC),
        suppressed_rule_ids=suppressed,
    )


async def test_suppressed_rule_id_never_raised_as_a_finding() -> None:
    findings = [_finding("S105"), _finding("S106")]
    engine = RulesEngine(_FakeConfigRepository(_config(("S105",))))

    result = await engine.filter_suppressed(uuid4(), findings)

    assert [f.rule_id for f in result] == ["S106"]


async def test_suppression_with_no_matching_finding_is_a_fail_open_no_op() -> None:
    findings = [_finding("S106")]
    engine = RulesEngine(_FakeConfigRepository(_config(("typo'd-rule-id",))))

    result = await engine.filter_suppressed(uuid4(), findings)

    assert result == findings


async def test_missing_config_passes_all_findings_through() -> None:
    findings = [_finding("S105")]
    engine = RulesEngine(_FakeConfigRepository(None))

    result = await engine.filter_suppressed(uuid4(), findings)

    assert result == findings
