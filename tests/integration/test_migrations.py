import os
import re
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
    "rule_acceptance_stat",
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


async def test_rls_is_forced_not_just_enabled(migrated_db_dsn: str) -> None:
    """`relrowsecurity` alone is NOT sufficient evidence RLS actually
    protects anything: PostgreSQL exempts a table's OWNER from RLS unless
    `FORCE ROW LEVEL SECURITY` is also set, and the app's own migration
    role owns every table here. A prior version of this test checked only
    `relrowsecurity` and passed while RLS was completely inert for the
    app's own connection — verified directly (memory_chunk.py's cra_app
    role migration changelog). This test would have caught that."""
    conn = await asyncpg.connect(migrated_db_dsn)
    try:
        rows = await conn.fetch(
            "SELECT relname FROM pg_class "
            "WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace "
            "AND relrowsecurity AND relforcerowsecurity"
        )
    finally:
        await conn.close()
    forced_tables = {row["relname"] for row in rows}
    assert forced_tables == _TENANT_SCOPED_RLS_TABLES


async def test_app_role_is_not_a_superuser_and_cannot_bypass_rls(
    migrated_db_dsn: str,
) -> None:
    """The migration/admin role (`cra` locally) is a Postgres superuser,
    which bypasses RLS unconditionally regardless of FORCE — no schema
    change can fix that. The actual defense-in-depth (SPEC §16.9) depends
    entirely on the *application* connecting as a different, genuinely
    restricted role (created by migration 0f74bcc48afb)."""
    conn = await asyncpg.connect(migrated_db_dsn)
    try:
        row = await conn.fetchrow(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'cra_app'"
        )
    finally:
        await conn.close()
    assert row is not None, "cra_app role was not created by the migration"
    assert row["rolsuper"] is False
    assert row["rolbypassrls"] is False


async def test_cra_app_role_is_actually_blocked_from_cross_tenant_reads(
    migrated_db_dsn: str,
) -> None:
    """The real, end-to-end proof: insert a row scoped to one repository,
    then read it back as `cra_app` (the role the running application
    actually uses) with a *different* tenant GUC set. Zero rows must come
    back — this is the exact scenario a prior, incomplete fix (FORCE
    ROW LEVEL SECURITY alone, without a non-superuser role) still failed."""
    admin_conn = await asyncpg.connect(migrated_db_dsn)
    try:
        repository_id = await admin_conn.fetchval(
            "INSERT INTO repository (owner, name, default_branch, languages, "
            "installation_id, status) VALUES ('t', 'r', 'main', '{}', 'i', "
            "'active') RETURNING id"
        )
    finally:
        await admin_conn.close()

    # Same host/port/dbname as the admin DSN, credentials swapped to the
    # restricted role the migration created.
    app_dsn = re.sub(r"//[^@]+@", "//cra_app:cra_app@", migrated_db_dsn)

    app_conn = await asyncpg.connect(app_dsn)
    try:
        await app_conn.execute(
            "SELECT set_config('app.current_repository_id', $1, false)",
            str(repository_id),
        )
        await app_conn.execute(
            "INSERT INTO memory_chunk (repository_id, chunk_type, content, "
            "embedding, use_count, created_at) VALUES "
            "($1, 'test', 'tenant-isolation-probe', "
            + "'["
            + ",".join(["0.1"] * 1536)
            + "]', 0, now())",
            repository_id,
        )

        await app_conn.execute(
            "SELECT set_config('app.current_repository_id', "
            "'00000000-0000-0000-0000-000000000000', false)"
        )
        wrong_tenant_count = await app_conn.fetchval(
            "SELECT count(*) FROM memory_chunk WHERE content = "
            "'tenant-isolation-probe'"
        )

        await app_conn.execute(
            "SELECT set_config('app.current_repository_id', $1, false)",
            str(repository_id),
        )
        correct_tenant_count = await app_conn.fetchval(
            "SELECT count(*) FROM memory_chunk WHERE content = "
            "'tenant-isolation-probe'"
        )
    finally:
        await app_conn.close()

    assert wrong_tenant_count == 0
    assert correct_tenant_count == 1
