"""Shared helpers for the execution engine: job queue, execution logs and notifications."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from app.db import Connection

TERMINAL = {"completed", "failed", "cancelled"}


async def enqueue(
    conn: Connection,
    kind: str,
    payload: dict[str, Any],
    organization_id: str | None = None,
    delay_seconds: float = 0,
) -> None:
    await conn.execute(
        "insert into public.jobs (organization_id, kind, payload, run_at) values ($1::uuid, $2, $3::jsonb, $4)",
        organization_id,
        kind,
        json.dumps(payload),
        datetime.now(UTC) + timedelta(seconds=delay_seconds),
    )


async def log(
    conn: Connection,
    *,
    organization_id: str,
    root_task_id: str | None,
    event: str,
    message: str,
    task_id: str | None = None,
    agent_id: str | None = None,
    level: str = "info",
    data: dict[str, Any] | None = None,
) -> None:
    await conn.execute(
        """
        insert into public.execution_logs
          (organization_id, root_task_id, task_id, agent_id, level, event, message, data)
        values ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5, $6, $7, $8::jsonb)
        """,
        organization_id,
        root_task_id,
        task_id,
        agent_id,
        level,
        event,
        message[:4000],
        json.dumps(data or {}, default=str),
    )


async def notify(
    conn: Connection,
    *,
    organization_id: str,
    kind: str,
    title: str,
    body: str = "",
    link: str | None = None,
    user_id: str | None = None,
) -> None:
    await conn.execute(
        """insert into public.notifications (organization_id, user_id, kind, title, body, link)
           values ($1::uuid, $2::uuid, $3, $4, $5, $6)""",
        organization_id,
        user_id,
        kind,
        title[:200],
        body[:2000],
        link,
    )
    # Web push delivery (Phase 8) hooks in here when configured.
    from app.push import queue_push  # local import: optional feature

    await queue_push(
        conn, organization_id=organization_id, user_id=user_id, title=title, body=body, link=link
    )
