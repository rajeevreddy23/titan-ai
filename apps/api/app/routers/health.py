from fastapi import APIRouter

from app.db import get_pool

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    async with get_pool().acquire() as conn:
        await conn.fetchval("select 1")
    return {"status": "ok", "database": "ok"}
