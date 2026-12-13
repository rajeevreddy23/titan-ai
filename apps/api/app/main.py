import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app import errors
from app.config import get_settings
from app.db import close_pool, open_pool
from app.ratelimit import RateLimitMiddleware
from app.routers import admin as admin_router
from app.routers import billing as billing_router
from app.routers import execution, health, knowledge, me, organizations, plans, workflows, workforce
from app.routers import integrations as integrations_router
from app.routers import push as push_router

log = logging.getLogger("titan")


def _check_config() -> None:
    """Fail fast on settings production cannot run without; warn about optional ones."""
    s = get_settings()
    if s.environment != "production":
        return
    if not s.supabase_url and not s.supabase_jwt_secret:
        raise RuntimeError("SUPABASE_URL (or SUPABASE_JWT_SECRET) is required in production")
    if s.public_web_url.startswith("http://localhost"):
        raise RuntimeError("PUBLIC_WEB_URL must be set to the deployed web app URL in production")
    if not s.has_model_keys:
        log.warning(
            "No ANTHROPIC_API_KEY or GEMINI_API_KEY: every task runs on the labelled offline demo model"
        )
    if not s.encryption_key:
        log.warning("ENCRYPTION_KEY is not set: integrations cannot be connected")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    _check_config()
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
        # Interactive docs are for development; the schema is published in docs/openapi.json.
        docs_url=None if settings.environment == "production" else "/docs",
        redoc_url=None,
        openapi_url=None if settings.environment == "production" else "/openapi.json",
    )
    production = settings.environment == "production"

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        if production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
        return response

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
        admin_router,
        billing_router,
    ):
        app.include_router(module.router)
    return app


app = create_app()
