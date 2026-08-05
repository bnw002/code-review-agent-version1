import asyncio
from logging.config import fileConfig

from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context

# Import every ORM module so its class registers on Base.metadata before
# autogenerate/upgrade runs (CRA-P2-02).
from app.config.settings import get_settings
from app.models.orm import (  # noqa: F401
    audit_log,
    feature_flag_override,
    feedback,
    finding,
    llm_call_log,
    memory_chunk,
    repository,
    repository_config,
    review,
    review_task,
    rule_acceptance_stat,
    user,
    user_repository_role,
)
from app.models.orm.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    # CRA-P2-03: the full Settings tree now exists, so the DSN is resolved
    # through it like everywhere else (CODE-10) rather than a direct
    # os.environ read.
    return get_settings().database.dsn


def _do_run_migrations(connection: Connection) -> None:
    # Runs inside connection.run_sync() below — context.configure(),
    # context.begin_transaction(), and context.run_migrations() are all
    # synchronous Alembic APIs (begin_transaction() returns a sync proxy,
    # not an async context manager), even though the surrounding engine is
    # async. This is Alembic's documented async-migration pattern.
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = create_async_engine(get_url())
    async with connectable.connect() as connection:
        await connection.run_sync(_do_run_migrations)
    await connectable.dispose()


asyncio.run(run_migrations_online())
