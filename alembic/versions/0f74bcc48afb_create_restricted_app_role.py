"""create_restricted_app_role

Revision ID: 0f74bcc48afb
Revises: 4f2770575a58
Create Date: 2026-08-04 18:39:42.908100

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0f74bcc48afb"
down_revision: str | None = "4f2770575a58"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

# The prior migration's FORCE ROW LEVEL SECURITY fix turned out to still
# be inert: `cra` (the only role in this database) is the bootstrap
# Postgres superuser — a side effect of Docker's POSTGRES_USER=cra
# provisioning it as the initdb superuser, not a deliberate choice — and
# PostgreSQL superusers bypass RLS unconditionally, FORCE or not (verified
# directly: rolsuper=t, rolbypassrls=t for `cra`; a cross-tenant row
# remained visible even after the FORCE migration). There is no schema-
# level fix for this — it requires a genuinely non-superuser role, which
# didn't exist anywhere in this database until now. `cra` remains the
# migration/admin identity (DDL privileges); the application's own
# runtime connection (app/api/deps.py) switches to this new role via
# Settings.database.app_dsn, so RLS actually applies to the connection
# that matters.
_APP_ROLE = "cra_app"


def upgrade() -> None:
    # current_database() used throughout, not a hardcoded "cra" — this
    # migration also runs against testcontainers' randomly-named database
    # (tests/integration/test_migrations.py), which surfaced the hardcoded
    # name as a real bug rather than a hypothetical one.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{_APP_ROLE}') THEN
                CREATE ROLE {_APP_ROLE} LOGIN PASSWORD 'cra_app'
                    NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
            END IF;
        END
        $$;
        """
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            EXECUTE format(
                'GRANT CONNECT ON DATABASE %I TO {_APP_ROLE}', current_database()
            );
        END
        $$;
        """
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}")
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public "
        f"TO {_APP_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {_APP_ROLE}"
    )


def downgrade() -> None:
    op.execute(f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {_APP_ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {_APP_ROLE}")
    op.execute(
        f"""
        DO $$
        BEGIN
            EXECUTE format(
                'REVOKE CONNECT ON DATABASE %I FROM {_APP_ROLE}', current_database()
            );
        END
        $$;
        """
    )
    op.execute(f"DROP OWNED BY {_APP_ROLE}")
    op.execute(f"DROP ROLE IF EXISTS {_APP_ROLE}")
