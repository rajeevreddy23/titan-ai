"""Background worker: claims jobs from the Postgres queue and runs them concurrently.

Run it with `python -m app.worker`. Independent tasks of an objective are separate
jobs, so they execute in parallel up to WORKER_CONCURRENCY.
"""

import asyncio
import json
import logging
import os
import socket
from typing import Any

import asyncpg

from app.config import get_settings
from app.db import close_pool, open_pool

log = logging.getLogger("titan.worker")
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}"


async def dispatch(pool: asyncpg.Pool, kind: str, payload: dict[str, Any]) -> None:
    from app.engine import commander, runner, workflows

    if kind == "plan":
        await commander.plan_objective(pool, payload["root_id"])
    elif kind == "run_task":
        await runner.run_task(pool, payload["task_id"])
    elif kind == "resume_task":
        await runner.run_task(pool, payload["task_id"], resume=True)
    elif kind == "start_verification":
        await commander.start_verification(pool, payload["root_id"])
    elif kind == "verify":
        await commander.run_verification(pool, payload["task_id"])
    elif kind == "after_verification":
        await commander.after_verification(pool, payload["task_id"], payload["root_id"])
    elif kind == "start_workflow":
        await workflows.start_run(pool, payload["run_id"])
    elif kind == "workflow_node":
        await workflows.run_node(pool, payload["task_id"])
    elif kind == "schedule_tick":
        await workflows.schedule_tick(pool)
    elif kind == "ingest_source":
        from app.knowledge import ingest

        await ingest.ingest_source(pool, payload["source_id"])
    elif kind == "send_push":
        from app import push

        await push.send_push(pool, payload)
    else:
        raise ValueError(f"Unknown job kind {kind}")


async def claim(pool: asyncpg.Pool, limit: int) -> list[asyncpg.Record]:
    async with pool.acquire() as conn:
        # Re-queue jobs whose worker died.
        await conn.execute(
            """update public.jobs set status = 'queued', locked_by = null
               where status = 'running' and locked_at < now() - interval '20 minutes'"""
        )
        return await conn.fetch(
            """
            update public.jobs set status = 'running', locked_by = $1, locked_at = now(), attempts = attempts + 1
            where id in (
              select id from public.jobs where status = 'queued' and run_at <= now()
              order by run_at, id for update skip locked limit $2)
            returning id, kind, payload, attempts
            """,
            WORKER_ID,
            limit,
        )


async def handle(pool: asyncpg.Pool, job: asyncpg.Record) -> None:
    payload = json.loads(job["payload"]) if isinstance(job["payload"], str) else job["payload"]
    try:
        await dispatch(pool, job["kind"], payload)
    except Exception as exc:
        log.exception("job %s (%s) failed", job["id"], job["kind"])
        retry = job["attempts"] < get_settings().job_max_attempts
        async with pool.acquire() as conn:
            await conn.execute(
                """update public.jobs set status = $2, last_error = $3,
                     run_at = now() + make_interval(secs => $4) where id = $1""",
                job["id"],
                "queued" if retry else "failed",
                f"{type(exc).__name__}: {exc}"[:2000],
                10 * job["attempts"],
            )
        return
    async with pool.acquire() as conn:
        await conn.execute("update public.jobs set status = 'done' where id = $1", job["id"])


async def drain(pool: asyncpg.Pool, max_rounds: int = 500) -> None:
    """Process jobs until the queue is empty (used by tests and the CLI)."""
    for _ in range(max_rounds):
        jobs = await claim(pool, get_settings().worker_concurrency)
        if not jobs:
            async with pool.acquire() as conn:
                waiting = await conn.fetchval("select count(*) from public.jobs where status = 'queued'")
            if not waiting:
                return
            await asyncio.sleep(0.05)
            async with pool.acquire() as conn:
                await conn.execute("update public.jobs set run_at = now() where status = 'queued'")
            continue
        await asyncio.gather(*(handle(pool, j) for j in jobs))


async def run_forever(pool: asyncpg.Pool, stop: asyncio.Event | None = None) -> None:
    settings = get_settings()
    running: set[asyncio.Task[None]] = set()
    last_tick = 0.0
    loop = asyncio.get_running_loop()
    while not (stop and stop.is_set()):
        if loop.time() - last_tick > 60:
            last_tick = loop.time()
            from app.engine import workflows

            try:
                await workflows.schedule_tick(pool)
            except Exception:
                log.exception("schedule tick failed")
        free = settings.worker_concurrency - len(running)
        if free > 0:
            for job in await claim(pool, free):
                t = asyncio.create_task(handle(pool, job))
                running.add(t)
                t.add_done_callback(running.discard)
        await asyncio.sleep(settings.worker_poll_seconds)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    pool = await open_pool()
    log.info("worker %s started", WORKER_ID)
    try:
        await run_forever(pool)
    finally:
        await close_pool()


if __name__ == "__main__":
    asyncio.run(main())
