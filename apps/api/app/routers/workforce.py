"""Phase 2-3: model catalogue, tools, templates and AI employees."""

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import audit
from app.ai.catalog import provider_available
from app.auth import CurrentUserDep
from app.db import get_pool, system_role, user_transaction
from app.engine.agents import create_from_template
from app.rbac import OrgRole, load_org
from app.routers.deps import row_dict
from app.tools.registry import all_tools

router = APIRouter(tags=["workforce"])

Department = Literal[
    "command",
    "research",
    "engineering",
    "data",
    "marketing",
    "operations",
    "customer_experience",
    "quality_security",
    "custom",
]
Access = Literal["write", "external", "high_impact"]


@router.get("/models")
async def list_models() -> list[dict[str, Any]]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch("select * from public.ai_models where is_active order by sort_order")
    return [
        {
            **row_dict(r),
            "input_price_per_mtok": float(r["input_price_per_mtok"])
            if r["input_price_per_mtok"] is not None
            else None,
            "output_price_per_mtok": float(r["output_price_per_mtok"])
            if r["output_price_per_mtok"] is not None
            else None,
            "available": provider_available(r["provider"]),
        }
        for r in rows
    ]


@router.get("/tools")
async def list_tools() -> list[dict[str, Any]]:
    return [
        {
            "name": t.name,
            "label": t.label,
            "description": t.description,
            "access": t.access,
            "server": t.server,
        }
        for t in all_tools()
    ]


@router.get("/agent-templates")
async def list_templates() -> list[dict[str, Any]]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch("select * from public.agent_templates order by sort_order")
    return [dict(r) for r in rows]


class Permission(BaseModel):
    access: Access
    requires_approval: bool = True


class AgentIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    avatar: str = Field(default="bot", max_length=40)
    department: Department = "custom"
    designation: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=2000)
    system_instructions: str = Field(min_length=10, max_length=20000)
    model: str
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    knowledge_scopes: list[Literal["user", "organization", "project", "agent", "task"]] = ["organization"]
    tools: list[str] = []
    permissions: list[Permission] = []
    max_execution_seconds: int = Field(default=300, ge=10, le=3600)
    max_steps: int = Field(default=12, ge=1, le=50)
    max_tokens_per_task: int = Field(default=200000, ge=1000, le=5000000)
    is_active: bool = True


AGENT_SELECT = """
    select a.id::text, a.name, a.avatar, a.department::text, a.designation, a.description, a.system_instructions,
           a.model, a.effort, a.knowledge_scopes, a.max_execution_seconds, a.max_steps, a.max_tokens_per_task,
           a.is_active, a.is_system, a.template_slug, a.created_at, a.updated_at,
           coalesce((select array_agg(tool_name order by tool_name) from public.agent_tools t where t.agent_id = a.id), '{}') as tools,
           coalesce((select json_agg(json_build_object('access', p.access, 'requires_approval', p.requires_approval))
                     from public.agent_permissions p where p.agent_id = a.id), '[]') as permissions,
           (select count(*) from public.tasks t where t.agent_id = a.id)::int as task_count,
           (select count(*) from public.tasks t where t.agent_id = a.id and t.status = 'completed')::int as completed_count,
           (select t.title from public.tasks t where t.agent_id = a.id and t.status in ('running','waiting_for_approval')
              order by t.started_at desc limit 1) as current_task
    from public.agents a
"""


def _agent(row: Any) -> dict[str, Any]:
    return row_dict(row, ("permissions",))


async def _check_limit(conn: Any, org_id: str) -> None:
    limit = await conn.fetchval(
        """select (p.limits ->> 'ai_employees')::int from public.subscriptions s join public.plans p on p.id = s.plan_id
           where s.organization_id = $1::uuid""",
        org_id,
    )
    if limit is not None and limit >= 0:
        count = await conn.fetchval(
            "select count(*) from public.agents where organization_id = $1::uuid and not is_system", org_id
        )
        if count >= limit:
            raise HTTPException(402, f"Your plan allows {limit} AI employees. Upgrade to add more.")


async def _validate_refs(conn: Any, body: AgentIn) -> None:
    if not await conn.fetchval("select 1 from public.ai_models where id = $1 and is_active", body.model):
        raise HTTPException(422, "Unknown model")
    known = {t.name for t in all_tools()}
    unknown = [t for t in body.tools if t not in known]
    if unknown:
        raise HTTPException(422, f"Unknown tools: {', '.join(unknown)}")


async def _write_tools(conn: Any, agent_id: str, org_id: str, body: AgentIn) -> None:
    await conn.execute("delete from public.agent_tools where agent_id = $1::uuid", agent_id)
    await conn.execute("delete from public.agent_permissions where agent_id = $1::uuid", agent_id)
    for tool in sorted(set(body.tools)):
        await conn.execute(
            "insert into public.agent_tools (agent_id, organization_id, tool_name) values ($1::uuid, $2::uuid, $3)",
            agent_id,
            org_id,
            tool,
        )
    for p in body.permissions:
        await conn.execute(
            """insert into public.agent_permissions (agent_id, organization_id, access, requires_approval)
               values ($1::uuid, $2::uuid, $3, $4) on conflict (agent_id, access) do update set requires_approval = excluded.requires_approval""",
            agent_id,
            org_id,
            p.access,
            p.access == "high_impact" or p.requires_approval,
        )


@router.get("/organizations/{slug}/agents")
async def list_agents(slug: str, user: CurrentUserDep) -> list[dict[str, Any]]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            AGENT_SELECT + " where a.organization_id = $1::uuid order by a.is_system desc, a.created_at",
            org.id,
        )
    return [_agent(r) for r in rows]


@router.get("/organizations/{slug}/agents/{agent_id}")
async def get_agent(slug: str, agent_id: str, user: CurrentUserDep) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        row = await conn.fetchrow(
            AGENT_SELECT + " where a.organization_id = $1::uuid and a.id = $2::uuid", org.id, agent_id
        )
        if row is None:
            raise HTTPException(404, "Employee not found")
        recent = await conn.fetch(
            """select id::text, parent_id::text as root_id, title, status::text, started_at, completed_at, tokens_used
               from public.tasks where agent_id = $1::uuid order by created_at desc limit 20""",
            agent_id,
        )
    return {**_agent(row), "recent_tasks": [dict(r) for r in recent]}


@router.post("/organizations/{slug}/agents", status_code=201)
async def create_agent(slug: str, body: AgentIn, user: CurrentUserDep, request: Request) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        await _check_limit(conn, org.id)
        await _validate_refs(conn, body)
        agent_id = await conn.fetchval(
            """insert into public.agents (organization_id, name, avatar, department, designation, description,
                 system_instructions, model, effort, knowledge_scopes, max_execution_seconds, max_steps,
                 max_tokens_per_task, is_active, created_by)
               values ($1::uuid, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15::uuid) returning id::text""",
            org.id,
            body.name,
            body.avatar,
            body.department,
            body.designation,
            body.description,
            body.system_instructions,
            body.model,
            body.effort,
            body.knowledge_scopes,
            body.max_execution_seconds,
            body.max_steps,
            body.max_tokens_per_task,
            body.is_active,
            user.id,
        )
        await _write_tools(conn, agent_id, org.id, body)
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="agent.created",
            target_type="agent",
            target_id=agent_id,
            metadata={"name": body.name},
            request=request,
        )
        row = await conn.fetchrow(AGENT_SELECT + " where a.id = $1::uuid", agent_id)
    return _agent(row)


@router.post("/organizations/{slug}/agents/hire", status_code=201)
async def hire_from_template(
    slug: str, body: dict[str, str], user: CurrentUserDep, request: Request
) -> dict[str, Any]:
    template = body.get("template", "")
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        if template in ("commander", "quality-assurance"):
            raise HTTPException(422, "System employees are provided automatically")
        await _check_limit(conn, org.id)
        if not await conn.fetchval("select 1 from public.agent_templates where slug = $1", template):
            raise HTTPException(404, "Template not found")
        agent_id = await create_from_template(
            conn, org.id, template, created_by=user.id, name=body.get("name") or None
        )
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="agent.hired",
            target_type="agent",
            target_id=agent_id,
            metadata={"template": template},
            request=request,
        )
        row = await conn.fetchrow(AGENT_SELECT + " where a.id = $1::uuid", agent_id)
    return _agent(row)


@router.put("/organizations/{slug}/agents/{agent_id}")
async def update_agent(
    slug: str, agent_id: str, body: AgentIn, user: CurrentUserDep, request: Request
) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        await _validate_refs(conn, body)
        is_system = await conn.fetchval(
            "select is_system from public.agents where id = $1::uuid and organization_id = $2::uuid",
            agent_id,
            org.id,
        )
        if is_system is None:
            raise HTTPException(404, "Employee not found")
        if is_system and not body.is_active:
            raise HTTPException(422, "System employees cannot be deactivated")
        await conn.execute(
            """update public.agents set name=$2, avatar=$3, department=$4, designation=$5, description=$6,
                 system_instructions=$7, model=$8, effort=$9, knowledge_scopes=$10, max_execution_seconds=$11,
                 max_steps=$12, max_tokens_per_task=$13, is_active=$14 where id=$1::uuid""",
            agent_id,
            body.name,
            body.avatar,
            body.department,
            body.designation,
            body.description,
            body.system_instructions,
            body.model,
            body.effort,
            body.knowledge_scopes,
            body.max_execution_seconds,
            body.max_steps,
            body.max_tokens_per_task,
            body.is_active,
        )
        await _write_tools(conn, agent_id, org.id, body)
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="agent.updated",
            target_type="agent",
            target_id=agent_id,
            metadata={"name": body.name},
            request=request,
        )
        row = await conn.fetchrow(AGENT_SELECT + " where a.id = $1::uuid", agent_id)
    return _agent(row)


@router.post("/organizations/{slug}/agents/{agent_id}/duplicate", status_code=201)
async def duplicate_agent(slug: str, agent_id: str, user: CurrentUserDep, request: Request) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        await _check_limit(conn, org.id)
        new_id = await conn.fetchval(
            """insert into public.agents (organization_id, template_slug, name, avatar, department, designation, description,
                 system_instructions, model, effort, knowledge_scopes, max_execution_seconds, max_steps, max_tokens_per_task,
                 is_active, created_by)
               select organization_id, template_slug, left(name || ' (copy)', 80), avatar, department, designation, description,
                 system_instructions, model, effort, knowledge_scopes, max_execution_seconds, max_steps, max_tokens_per_task,
                 true, $3::uuid
               from public.agents where id = $1::uuid and organization_id = $2::uuid and not is_system returning id::text""",
            agent_id,
            org.id,
            user.id,
        )
        if new_id is None:
            raise HTTPException(404, "Employee not found")
        await conn.execute(
            """insert into public.agent_tools (agent_id, organization_id, tool_name, config)
               select $2::uuid, organization_id, tool_name, config from public.agent_tools where agent_id = $1::uuid""",
            agent_id,
            new_id,
        )
        await conn.execute(
            """insert into public.agent_permissions (agent_id, organization_id, access, requires_approval)
               select $2::uuid, organization_id, access, requires_approval from public.agent_permissions where agent_id = $1::uuid""",
            agent_id,
            new_id,
        )
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="agent.duplicated",
            target_type="agent",
            target_id=new_id,
            metadata={"from": agent_id},
            request=request,
        )
        row = await conn.fetchrow(AGENT_SELECT + " where a.id = $1::uuid", new_id)
    return _agent(row)


@router.delete("/organizations/{slug}/agents/{agent_id}", status_code=204)
async def delete_agent(slug: str, agent_id: str, user: CurrentUserDep, request: Request) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        result = await conn.execute(
            "delete from public.agents where id = $1::uuid and organization_id = $2::uuid and not is_system",
            agent_id,
            org.id,
        )
        if result != "DELETE 1":
            raise HTTPException(404, "Employee not found or is a system employee")
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="agent.deleted",
            target_type="agent",
            target_id=agent_id,
            request=request,
        )
    return Response(status_code=204)


@router.post("/organizations/{slug}/workforce/bootstrap", status_code=204)
async def bootstrap_workforce(slug: str, user: CurrentUserDep) -> Response:
    """Create the system employees (and a starter team if the workforce is empty)."""
    from app.engine.agents import ensure_workforce

    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        async with system_role(conn):
            await ensure_workforce(conn, org.id)
    return Response(status_code=204)
