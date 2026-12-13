"""Database access.

Every request that acts for a user runs inside a transaction that adopts the
Supabase ``authenticated`` role and that user's JWT claims. Postgres row-level
security therefore applies to the API exactly as it would to a direct Supabase
client, so a bug in an endpoint cannot leak another organization's rows.
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, TypeAlias

import asyncpg

from app.config import get_settings

if TYPE_CHECKING:
    from asyncpg.pool import PoolConnectionProxy

    Connection: TypeAlias = PoolConnectionProxy[asyncpg.Record]  # noqa: UP040
else:
    Connection = asyncpg.Connection

_pool: asyncpg.Pool | None = None


async def open_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            get_settings().database_url,
            min_size=1,
            max_size=10,
            # Required behind Supabase's transaction-mode pooler.
            statement_cache_size=0,
        )
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database pool is not open")
    return _pool


@asynccontextmanager
async def user_transaction(claims: dict[str, Any]) -> AsyncIterator[Connection]:
    """A transaction scoped to one authenticated user, with RLS enforced."""
    async with get_pool().acquire() as conn, conn.transaction():
        await conn.execute("select set_config('request.jwt.claims', $1, true)", json.dumps(claims))
        await conn.execute("set local role authenticated")
        yield conn


@asynccontextmanager
async def system_role(conn: Connection) -> AsyncIterator[Connection]:
    """Temporarily leave the user role inside a user transaction.

    Only for writes that clients must never make themselves, such as audit
    log entries. Keep the body small and never run user-supplied SQL in it.
    """
    await conn.execute("reset role")
    try:
        yield conn
    finally:
        await conn.execute("set local role authenticated")
