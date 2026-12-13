import json
from typing import Any

from fastapi import Request

from app.db import Connection, system_role


async def record(
    conn: Connection,
    *,
    actor_id: str,
    action: str,
    organization_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    """Append an audit entry in the caller's transaction, so it commits or rolls back with the change."""
    ip = request.client.host if request and request.client else None
    agent = request.headers.get("user-agent") if request else None
    async with system_role(conn):
        await conn.execute(
            """
            insert into public.audit_logs
              (organization_id, actor_id, action, target_type, target_id, metadata, ip_address, user_agent)
            values ($1::uuid, $2::uuid, $3, $4, $5, $6::jsonb, $7::inet, $8)
            """,
            organization_id,
            actor_id,
            action,
            target_type,
            target_id,
            json.dumps(metadata or {}),
            ip,
            agent,
        )
