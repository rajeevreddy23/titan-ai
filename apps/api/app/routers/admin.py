"""Platform administration for super admins: overview, plan editor, organization plans."""

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app import audit
from app.auth import CurrentUser, CurrentUserDep
from app.db import Connection, system_role, user_transaction

router = APIRouter(prefix="/admin", tags=["admin"])

LIMIT_KEYS = (
    "members",
    "ai_employees",
    "workflows",
    "monthly_tasks",
    "monthly_tokens",
    "knowledge_storage_mb",
    "integrations",
)


class PlanUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=300)
    price_monthly_cents: int | None = Field(default=None, ge=0)
    limits: dict[str, int]
    features: list[str] = Field(default_factory=list, max_length=20)
    is_active: bool = True
    stripe_price_id: str | None = Field(default=None, pattern=r"^price_[A-Za-z0-9]+$")


class OrgPlanUpdate(BaseModel):
    plan_id: str


async def _require_super_admin(conn: Connection, user: CurrentUser) -> None:
    if not await conn.fetchval("select public.is_super_admin()"):
        raise HTTPException(status_code=403, detail="Platform super admins only")


@router.get("/overview")
async def overview(user: CurrentUserDep) -> dict[str, Any]:
    month = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    async with user_transaction(user.claims) as conn:
        await _require_super_admin(conn, user)
        async with system_role(conn):
            totals = await conn.fetchrow(
                """select (select count(*) from public.organizations) as organizations,
                          (select count(*) from public.users) as users,
                          (select count(*) from public.agents where is_active) as ai_employees,
                          (select count(*) from public.tasks where kind = 'objective' and created_at >= $1) as objectives_month,
                          (select coalesce(sum(input_tokens + output_tokens), 0) from public.usage_records
                             where created_at >= $1)::bigint as tokens_month,
                          (select sum(estimated_cost_usd) from public.usage_records where created_at >= $1)
                             as estimated_cost_month""",
                month,
            )
            orgs = await conn.fetch(
                """select o.id::text, o.name, o.slug, o.created_at, s.plan_id,
                          (select count(*) from public.organization_members m where m.organization_id = o.id) as members,
                          (select count(*) from public.tasks t where t.organization_id = o.id and t.kind = 'objective'
                             and t.created_at >= $1) as objectives_month,
                          (select coalesce(sum(u.input_tokens + u.output_tokens), 0) from public.usage_records u
                             where u.organization_id = o.id and u.created_at >= $1)::bigint as tokens_month
                   from public.organizations o left join public.subscriptions s on s.organization_id = o.id
                   order by o.created_at desc limit 500""",
                month,
            )
            plans = await conn.fetch(
                """select id, name, description, price_monthly_cents, limits, features, is_active, sort_order,
                          stripe_price_id
                   from public.plans order by sort_order"""
            )
    return {
        "totals": dict(totals) if totals else {},
        "organizations": [dict(r) for r in orgs],
        "plans": [
            dict(r)
            | {
                "limits": json.loads(r["limits"]) if isinstance(r["limits"], str) else r["limits"],
                "features": json.loads(r["features"]) if isinstance(r["features"], str) else r["features"],
            }
            for r in plans
        ],
        "limit_keys": list(LIMIT_KEYS),
    }


@router.put("/plans/{plan_id}")
async def update_plan(
    plan_id: str, body: PlanUpdate, user: CurrentUserDep, request: Request
) -> dict[str, bool]:
    unknown = set(body.limits) - set(LIMIT_KEYS)
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown limits: {', '.join(sorted(unknown))}")
    if any(v < -1 for v in body.limits.values()):
        raise HTTPException(status_code=422, detail="Limits must be -1 (unlimited) or higher")
    async with user_transaction(user.claims) as conn:
        await _require_super_admin(conn, user)
        async with system_role(conn):
            if plan_id == "free" and not body.is_active:
                raise HTTPException(
                    status_code=422, detail="The free plan is the default for new organizations"
                )
            updated = await conn.fetchval(
                """update public.plans set name = $2, description = $3, price_monthly_cents = $4,
                     limits = limits || $5::jsonb, features = $6::jsonb, is_active = $7, stripe_price_id = $8
                   where id = $1 returning id""",
                plan_id,
                body.name,
                body.description,
                body.price_monthly_cents,
                json.dumps(body.limits),
                json.dumps(body.features),
                body.is_active,
                body.stripe_price_id,
            )
        if updated is None:
            raise HTTPException(status_code=404, detail="Plan not found")
        await audit.record(
            conn,
            actor_id=user.id,
            action="plan.updated",
            target_type="plan",
            target_id=plan_id,
            metadata=body.model_dump(),
            request=request,
        )
    return {"ok": True}


@router.put("/organizations/{org_id}/plan")
async def set_org_plan(
    org_id: str, body: OrgPlanUpdate, user: CurrentUserDep, request: Request
) -> dict[str, bool]:
    async with user_transaction(user.claims) as conn:
        await _require_super_admin(conn, user)
        async with system_role(conn):
            if not await conn.fetchval(
                "select exists(select 1 from public.plans where id = $1)", body.plan_id
            ):
                raise HTTPException(status_code=422, detail="Unknown plan")
            updated = await conn.fetchval(
                """insert into public.subscriptions (organization_id, plan_id) values ($1::uuid, $2)
                   on conflict (organization_id) do update set plan_id = excluded.plan_id, updated_at = now()
                   returning organization_id""",
                org_id,
                body.plan_id,
            )
        await audit.record(
            conn,
            actor_id=user.id,
            action="organization.plan_changed",
            organization_id=org_id,
            target_type="organization",
            target_id=org_id,
            metadata={"plan_id": body.plan_id},
            request=request,
        )
    return {"ok": updated is not None}
