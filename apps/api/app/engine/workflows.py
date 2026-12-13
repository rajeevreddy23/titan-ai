"""Workflow execution (Phase 6). Filled in by the Workflow Studio."""

import asyncpg

from app.db import Connection


async def start_run(pool: asyncpg.Pool, run_id: str) -> None:  # pragma: no cover - replaced in Phase 6
    raise NotImplementedError


async def run_node(pool: asyncpg.Pool, task_id: str) -> None:  # pragma: no cover
    raise NotImplementedError


async def on_node_finished(conn: Connection, task_id: str) -> None:  # pragma: no cover
    raise NotImplementedError


async def schedule_tick(pool: asyncpg.Pool) -> None:
    return None
