"""Test fixtures.

Tests run against a real PostgreSQL database with the Supabase migrations
applied (plus a small shim for the auth schema), so row-level security is
exercised exactly as in production.
"""

import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import asyncpg
import jwt
import pytest
from httpx import ASGITransport, AsyncClient

ADMIN_DSN = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/postgres"
)
TEST_DB = "titan_api_test"
JWT_SECRET = "test-secret-with-enough-length-for-hs256-signing"

ROOT = Path(__file__).resolve().parents[3]
SHIM = Path(__file__).parent / "sql" / "supabase_shim.sql"
MIGRATIONS = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))

test_dsn = ADMIN_DSN.rsplit("/", 1)[0] + "/" + TEST_DB
os.environ["DATABASE_URL"] = test_dsn
os.environ["SUPABASE_JWT_SECRET"] = JWT_SECRET
os.environ["RATE_LIMIT_PER_MINUTE"] = "0"
os.environ["PUBLIC_WEB_URL"] = "http://web.test"


@pytest.fixture(scope="session")
async def database() -> AsyncIterator[str]:
    admin = await asyncpg.connect(ADMIN_DSN)
    await admin.execute(f"drop database if exists {TEST_DB} with (force)")
    await admin.execute(f"create database {TEST_DB}")
    await admin.close()
    conn = await asyncpg.connect(test_dsn)
    for path in [SHIM, *MIGRATIONS]:
        await conn.execute(path.read_text())
    await conn.close()
    yield test_dsn


@pytest.fixture(scope="session")
async def app(database: str) -> AsyncIterator[object]:
    from app.config import get_settings
    from app.db import close_pool, open_pool
    from app.main import create_app

    get_settings.cache_clear()
    application = create_app()
    await open_pool()
    yield application
    await close_pool()


@pytest.fixture
async def client(app: object) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://api.test") as c:  # type: ignore[arg-type]
        yield c


class ApiUser:
    def __init__(self, user_id: str, email: str):
        self.id = user_id
        self.email = email
        now = int(time.time())
        token = jwt.encode(
            {
                "sub": user_id,
                "email": email,
                "role": "authenticated",
                "aud": "authenticated",
                "iat": now,
                "exp": now + 3600,
            },
            JWT_SECRET,
            algorithm="HS256",
        )
        self.headers = {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def make_user(database: str) -> Callable[..., Awaitable[ApiUser]]:
    async def _make(email: str | None = None, super_admin: bool = False) -> ApiUser:
        user_id = str(uuid.uuid4())
        email = email or f"user-{user_id[:8]}@example.com"
        conn = await asyncpg.connect(database)
        try:
            await conn.execute(
                "insert into auth.users (id, email, raw_user_meta_data) values ($1::uuid, $2, $3::jsonb)",
                user_id,
                email,
                '{"full_name": "Test User"}',
            )
            if super_admin:
                await conn.execute(
                    "update public.users set is_super_admin = true where id = $1::uuid", user_id
                )
        finally:
            await conn.close()
        return ApiUser(user_id, email)

    return _make


def unique_slug(prefix: str = "org") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"
