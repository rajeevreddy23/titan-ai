"""Token and cost accounting."""

from datetime import UTC, datetime

from app.ai.catalog import ModelInfo
from app.ai.types import Usage
from app.db import Connection


async def record(
    conn: Connection,
    *,
    organization_id: str,
    model: ModelInfo,
    usage: Usage,
    agent_id: str | None = None,
    task_id: str | None = None,
) -> None:
    await conn.execute(
        """
        insert into public.usage_records
          (organization_id, agent_id, task_id, provider, model, input_tokens, output_tokens,
           cache_read_tokens, web_searches, estimated_cost_usd)
        values ($1::uuid, $2::uuid, $3::uuid, $4, $5, $6, $7, $8, $9, $10)
        """,
        organization_id,
        agent_id,
        task_id,
        model.provider,
        model.id,
        usage.input_tokens,
        usage.output_tokens,
        usage.cache_read_tokens,
        usage.web_searches,
        model.estimate_cost(usage),
    )


async def monthly_tokens(conn: Connection, organization_id: str) -> int:
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    value = await conn.fetchval(
        """select coalesce(sum(input_tokens + output_tokens), 0)::bigint from public.usage_records
           where organization_id = $1::uuid and created_at >= $2""",
        organization_id,
        start,
    )
    return int(value or 0)


async def plan_limit(conn: Connection, organization_id: str, key: str) -> int:
    value = await conn.fetchval(
        """select (p.limits ->> $2)::int from public.subscriptions s
           join public.plans p on p.id = s.plan_id where s.organization_id = $1::uuid""",
        organization_id,
        key,
    )
    return -1 if value is None else int(value)
