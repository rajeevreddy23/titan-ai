"""Web push notifications (VAPID).

Enabled only when VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY are set. Notifications
are always stored in the database first; push is an extra delivery channel, so
a failed push never fails the action that triggered it.
"""

import asyncio
import json
import logging
from typing import Any

import asyncpg

from app.config import get_settings
from app.db import Connection

log = logging.getLogger("titan.push")


def enabled() -> bool:
    s = get_settings()
    return bool(s.vapid_public_key and s.vapid_private_key)


async def queue_push(
    conn: Connection,
    *,
    organization_id: str,
    user_id: str | None,
    title: str,
    body: str,
    link: str | None,
) -> None:
    """Queue delivery to the target user's devices (or every member when user_id is null)."""
    if not enabled():
        return
    from app.engine.common import enqueue

    await enqueue(
        conn,
        "send_push",
        {
            "organization_id": organization_id,
            "user_id": user_id,
            "title": title[:120],
            "body": body[:300],
            "link": link,
        },
        organization_id=organization_id,
    )


def _send(sub: dict[str, Any], payload: str) -> int:
    """Blocking send; returns the HTTP status from the push service."""
    from pywebpush import WebPushException, webpush

    s = get_settings()
    try:
        resp = webpush(
            subscription_info={
                "endpoint": sub["endpoint"],
                "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
            },
            data=payload,
            vapid_private_key=s.vapid_private_key,
            vapid_claims={"sub": s.vapid_subject},
            timeout=10,
            ttl=3600,
        )
        return int(getattr(resp, "status_code", 201))
    except WebPushException as exc:
        return int(exc.response.status_code) if exc.response is not None else 0


async def send_push(pool: asyncpg.Pool, payload: dict[str, Any]) -> dict[str, int]:
    """Deliver one notification. Subscriptions the push service reports as gone are removed."""
    async with pool.acquire() as conn:
        subs = await conn.fetch(
            """select s.id::text, s.endpoint, s.p256dh, s.auth
               from public.push_subscriptions s
               where ($1::uuid is null or exists (select 1 from public.organization_members m
                                                  where m.user_id = s.user_id and m.organization_id = $1::uuid))
                 and ($2::uuid is null or s.user_id = $2::uuid)
                 and ($1::uuid is not null or $2::uuid is not null)""",
            payload.get("organization_id"),
            payload.get("user_id"),
        )
        link = payload.get("link")
        if link and link.startswith("/") and payload.get("organization_id"):
            slug = await conn.fetchval(
                "select slug from public.organizations where id = $1::uuid", payload["organization_id"]
            )
            link = f"/o/{slug}{link}"
    message = json.dumps({"title": payload["title"], "body": payload.get("body", ""), "link": link})
    sent = gone = failed = 0
    for sub in subs:
        status = await asyncio.to_thread(_send, dict(sub), message)
        async with pool.acquire() as conn:
            if 200 <= status < 300:
                sent += 1
                await conn.execute(
                    "update public.push_subscriptions set last_success_at = now() where id = $1::uuid",
                    sub["id"],
                )
            elif status in (404, 410):
                gone += 1
                await conn.execute("delete from public.push_subscriptions where id = $1::uuid", sub["id"])
            else:
                failed += 1
                log.warning("push to %s failed with status %s", sub["endpoint"][:60], status)
    return {"sent": sent, "gone": gone, "failed": failed}
