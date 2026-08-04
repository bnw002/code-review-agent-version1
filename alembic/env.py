import asyncio
import os
from logging.config import fileConfig

from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = None  # set to Base.metadata once app/models/orm exists (CRA-P2-02)


def get_url() -> str:
    # Temporary direct os.environ read — app/config/settings.py doesn't have
    # a `database` field until CRA-P2-03. Same env var .env.example defines.
    # Narrow, explicitly time-boxed exception to CODE-10 ("no direct
    # os.environ access outside app/config"): Alembic runs as a standalone
    # script outside the FastAPI/arq process and the app-wide Settings tree
    # doesn't have this field yet. CRA-P2-03 replaces this with
    # get_settings().database.dsn once it exists.
    return os.environ["CRA_DATABASE__DSN"]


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
