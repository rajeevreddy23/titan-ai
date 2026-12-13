import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import errors
from app.config import get_settings
from app.db import close_pool, open_pool
from app.ratelimit import RateLimitMiddleware
from app.routers import execution, health, knowledge, me, organizations, plans, workflows, workforce
from app.routers import integrations as integrations_router
from app.routers import push as push_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    pool = await open_pool()
    stop = asyncio.Event()
    worker_task = None
    if get_settings().run_embedded_worker:
        from app.worker import run_forever

        worker_task = asyncio.create_task(run_forever(pool, stop))
    yield
    stop.set()
    if worker_task:
        await asyncio.wait([worker_task], timeout=10)
    await close_pool()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="TITAN AI API",
        version="0.1.0",
        description="Backend for the TITAN AI multi-agent workforce platform.",
        lifespan=lifespan,
    )
    app.add_middleware(RateLimitMiddleware, per_minute=settings.rate_limit_per_minute)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    errors.install(app)
    for module in (
        health,
        me,
        plans,
        organizations,
        workforce,
        execution,
        workflows,
        knowledge,
        push_router,
        integrations_router,
    ):
        app.include_router(module.router)
    return app


app = create_app()
