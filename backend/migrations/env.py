import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

# Import feature table modules here as slices add them, so autogenerate sees them.
import app.audit  # noqa: E402, F401
import app.features.accounts.tables  # noqa: E402, F401
import app.features.candidates.tables  # noqa: E402, F401
import app.features.companies.discovery.tables  # noqa: E402, F401
import app.features.companies.tables  # noqa: E402, F401
import app.features.contacts.tables  # noqa: E402, F401
import app.features.exclusions.tables  # noqa: E402, F401
import app.features.opportunities.tables  # noqa: E402, F401
import app.features.outreach.tables  # noqa: E402, F401
import app.features.projects.tables  # noqa: E402, F401
import app.features.replies.tables  # noqa: E402, F401
import app.features.research.tables  # noqa: E402, F401
import app.features.runs.tables  # noqa: E402, F401
import app.features.schedules.tables  # noqa: E402, F401
import app.features.signals.tables  # noqa: E402, F401
import app.features.spend.tables  # noqa: E402, F401
import app.features.tasks.tables  # noqa: E402, F401
import app.features.templates.tables  # noqa: E402, F401
import app.features.vacancies.tables  # noqa: E402, F401
from app.config import get_settings
from app.db import metadata

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = metadata
DATABASE_URL = get_settings().database_url_direct


def run_migrations_offline() -> None:
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=target_metadata, compare_type=True
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    engine = create_async_engine(DATABASE_URL, poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
