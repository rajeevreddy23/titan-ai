from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import errors
from app.config import get_settings
from app.db import close_pool, open_pool
from app.ratelimit import RateLimitMiddleware
from app.routers import health, me, organizations, plans


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await open_pool()
    yield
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
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    errors.install(app)
    for module in (health, me, plans, organizations):
        app.include_router(module.router)
    return app


app = create_app()
