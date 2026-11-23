from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.config import get_settings

# Stable constraint names so Alembic autogenerate diffs stay predictable.
metadata = MetaData(
    naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)


@lru_cache
def get_engine() -> AsyncEngine:
    # statement_cache_size=0 keeps asyncpg working behind the Supabase pooler.
    return create_async_engine(
        get_settings().database_url,
        connect_args={"statement_cache_size": 0},
        pool_pre_ping=True,
    )


async def get_conn() -> AsyncIterator[AsyncConnection]:
    async with get_engine().begin() as conn:
        yield conn


@asynccontextmanager
async def open_conn() -> AsyncIterator[AsyncConnection]:
    # Short transaction outside a request dependency, e.g. per poll in an SSE stream,
    # so long responses never hold a pooled connection open.
    async with get_engine().begin() as conn:
        yield conn
