"""Translate database errors into HTTP responses."""

import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


def install(app: FastAPI) -> None:
    @app.exception_handler(asyncpg.PostgresError)
    async def _postgres_error(_: Request, exc: asyncpg.PostgresError) -> JSONResponse:
        code = getattr(exc, "sqlstate", None)
        message = getattr(exc, "message", None) or "Database error"
        if code == "23505":
            return JSONResponse({"detail": "Already exists"}, status_code=409)
        if code == "P0001":
            return JSONResponse({"detail": message}, status_code=409)
        if code == "P0002":
            return JSONResponse({"detail": message}, status_code=404)
        if code in {"42501", "28000"}:
            return JSONResponse({"detail": message}, status_code=403)
        if code in {"23514", "22P02", "23502"}:
            return JSONResponse({"detail": "Invalid input"}, status_code=422)
        return JSONResponse({"detail": "Internal database error"}, status_code=500)
