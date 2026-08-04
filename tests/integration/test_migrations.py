import os
import subprocess
import sys
from collections.abc import Iterator

import asyncpg
import pytest
from testcontainers.community.postgres import PostgresContainer

_TENANT_SCOPED_RLS_TABLES = {
    "review",
    "repository_config",
    "memory_chunk",
    "user_repository_role",
    "feature_flag_override",
    "review_task",
    "finding",
    "llm_call_log",
    "feedback",
}
_EXPECTED_TABLES = _TENANT_SCOPED_RLS_TABLES | {"repository", "user", "audit_log"}


@pytest.fixture(scope="module")
def migrated_db_dsn() -> Iterator[str]:
    """Runs the real `alembic upgrade head` (via subprocess, exactly like
    `scripts/migrate.sh`) against a throwaway pgvector/pg16 container, and
    yields the asyncpg DSN for verification queries."""
    with PostgresContainer("pgvector/pgvector:pg16", driver=None) as container:
        dsn = (
            f"postgresql://{container.username}:{container.password}"
            f"@{container.get_container_host_ip()}:{container.get_exposed_port(5432)}"
            f"/{container.dbname}"
        )
        env = {
            **os.environ,
            "CRA_DATABASE__DSN": f"postgresql+asyncpg://{dsn.split('://', 1)[1]}",
        }
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        yield dsn


async def test_migration_head_creates_all_tables(migrated_db_dsn: str) -> None:
    conn = await asyncpg.connect(migrated_db_dsn)
    try:
        rows = await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
    finally:
        await conn.close()
    actual_tables = {row["tablename"] for row in rows}
    assert actual_tables >= _EXPECTED_TABLES


async def test_rls_enabled_on_every_tenant_scoped_table(migrated_db_dsn: str) -> None:
    conn = await asyncpg.connect(migrated_db_dsn)
    try:
        rows = await conn.fetch(
            "SELECT relname FROM pg_class "
            "WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace "
            "AND relrowsecurity"
        )
    finally:
        await conn.close()
    rls_enabled_tables = {row["relname"] for row in rows}
    assert rls_enabled_tables == _TENANT_SCOPED_RLS_TABLES
