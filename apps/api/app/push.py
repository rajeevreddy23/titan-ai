"""Web push notifications. Enabled when VAPID keys are configured (Phase 8)."""

from app.db import Connection


async def queue_push(
    conn: Connection,
    *,
    organization_id: str,
    user_id: str | None,
    title: str,
    body: str,
    link: str | None,
) -> None:
    return None
