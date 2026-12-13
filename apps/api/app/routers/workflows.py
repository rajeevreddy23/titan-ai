"""Phase 6: Workflow Studio."""

import json
from typing import Any, Literal
from zoneinfo import available_timezones

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import audit
from app.auth import CurrentUserDep
from app.db import Connection, system_role, user_transaction
from app.engine import workflow_templates, workflows
from app.engine.agents import ensure_workforce
from app.rbac import OrgRole, load_org
from app.routers.deps import row_dict

router = APIRouter(tags=["workflows"])

NodeType = Literal[
    "trigger",
    "agent",
    "research",
    "data",
    "document",
    "api",
    "condition",
    "approval",
    "notification",
    "output",
]


class NodeIn(BaseModel):
    key: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    type: NodeType
    label: str = Field(min_length=1, max_length=120)
    config: dict[str, Any] = {}
    position_x: float = 0
    position_y: float = 0


class EdgeIn(BaseModel):
    source_key: str
    target_key: str
    branch: Literal["true", "false"] | None = None


class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    status: Literal["draft", "active"] = "draft"
    schedule_cron: str | None = Field(default=None, max_length=100)
    schedule_timezone: str = "UTC"
    nodes: list[NodeIn] = Field(default_factory=list, max_length=60)
    edges: list[EdgeIn] = Field(default_factory=list, max_length=200)


class RunIn(BaseModel):
    input: str = Field(default="", max_length=8000)


WORKFLOW_SELECT = """
    select w.id::text, w.name, w.description, w.status, w.schedule_cron, w.schedule_timezone, w.next_run_at,
           w.last_run_at, w.template_slug, w.created_at, w.updated_at,
           (select count(*) from public.workflow_nodes n where n.workflow_id = w.id)::int as node_count,
           (select count(*) from public.workflow_runs r where r.workflow_id = w.id)::int as run_count
    from public.workflows w
"""


def _validate(body: WorkflowIn) -> None:
    if body.schedule_cron:
        if not workflows.validate_cron(body.schedule_cron):
            raise HTTPException(422, "Schedule must be a valid 5-field cron expression")
        if body.schedule_timezone not in available_timezones():
            raise HTTPException(422, "Unknown time zone")
    error = workflows.validate_graph(
        [n.model_dump() for n in body.nodes], [e.model_dump() for e in body.edges]
    )
    if error and (body.status == "active" or body.nodes):
        raise HTTPException(422, error)


async def _write_graph(conn: Connection, workflow_id: str, org_id: str, body: WorkflowIn) -> None:
    await conn.execute("delete from public.workflow_edges where workflow_id = $1::uuid", workflow_id)
    await conn.execute("delete from public.workflow_nodes where workflow_id = $1::uuid", workflow_id)
    for n in body.nodes:
        await conn.execute(
            """insert into public.workflow_nodes (workflow_id, organization_id, key, type, label, config, position_x, position_y)
               values ($1::uuid, $2::uuid, $3, $4, $5, $6::jsonb, $7, $8)""",
            workflow_id,
            org_id,
            n.key,
            n.type,
            n.label,
            json.dumps(n.config),
            n.position_x,
            n.position_y,
        )
    for e in body.edges:
        await conn.execute(
            """insert into public.workflow_edges (workflow_id, organization_id, source_key, target_key, branch)
               values ($1::uuid, $2::uuid, $3, $4, $5)""",
            workflow_id,
            org_id,
            e.source_key,
            e.target_key,
            e.branch,
        )
    next_run = (
        workflows.next_run(body.schedule_cron, body.schedule_timezone)
        if body.schedule_cron and body.status == "active"
        else None
    )
    await conn.execute(
        "update public.workflows set next_run_at = $2 where id = $1::uuid", workflow_id, next_run
    )


async def _detail(conn: Connection, workflow_id: str, org_id: str) -> dict[str, Any]:
    row = await conn.fetchrow(
        WORKFLOW_SELECT + " where w.id = $1::uuid and w.organization_id = $2::uuid", workflow_id, org_id
    )
    if row is None:
        raise HTTPException(404, "Workflow not found")
    nodes = await conn.fetch(
        """select key, type, label, config, position_x, position_y from public.workflow_nodes
           where workflow_id = $1::uuid order by position_x, position_y""",
        workflow_id,
    )
    edges = await conn.fetch(
        "select source_key, target_key, branch from public.workflow_edges where workflow_id = $1::uuid",
        workflow_id,
    )
    runs = await conn.fetch(
        """select r.id::text, r.trigger, r.created_at, r.root_task_id::text as root_id, t.status::text as status,
                  t.completed_at, t.error, u.email as created_by_email
           from public.workflow_runs r left join public.tasks t on t.id = r.root_task_id
           left join public.users u on u.id = r.created_by
           where r.workflow_id = $1::uuid order by r.created_at desc limit 25""",
        workflow_id,
    )
    return {
        **dict(row),
        "nodes": [row_dict(n, ("config",)) for n in nodes],
        "edges": [dict(e) for e in edges],
        "runs": [dict(r) for r in runs],
    }


@router.get("/workflow-templates")
async def list_templates() -> list[dict[str, Any]]:
    return workflow_templates.TEMPLATES


@router.get("/organizations/{slug}/workflows")
async def list_workflows(slug: str, user: CurrentUserDep) -> list[dict[str, Any]]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            WORKFLOW_SELECT + " where w.organization_id = $1::uuid order by w.updated_at desc", org.id
        )
    return [dict(r) for r in rows]


@router.get("/organizations/{slug}/workflows/{workflow_id}")
async def get_workflow(slug: str, workflow_id: str, user: CurrentUserDep) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        return await _detail(conn, workflow_id, org.id)


@router.post("/organizations/{slug}/workflows", status_code=201)
async def create_workflow(
    slug: str, body: WorkflowIn, user: CurrentUserDep, request: Request
) -> dict[str, Any]:
    _validate(body)
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        await _check_limit(conn, org.id)
        workflow_id = await conn.fetchval(
            """insert into public.workflows (organization_id, name, description, status, schedule_cron, schedule_timezone, created_by)
               values ($1::uuid, $2, $3, $4, $5, $6, $7::uuid) returning id::text""",
            org.id,
            body.name,
            body.description,
            body.status,
            body.schedule_cron,
            body.schedule_timezone,
            user.id,
        )
        await _write_graph(conn, workflow_id, org.id, body)
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="workflow.created",
            target_type="workflow",
            target_id=workflow_id,
            request=request,
        )
        return await _detail(conn, workflow_id, org.id)


async def _check_limit(conn: Connection, org_id: str) -> None:
    limit = await conn.fetchval(
        """select (p.limits ->> 'workflows')::int from public.subscriptions s join public.plans p on p.id = s.plan_id
           where s.organization_id = $1::uuid""",
        org_id,
    )
    if limit is not None and limit >= 0:
        count = await conn.fetchval(
            "select count(*) from public.workflows where organization_id = $1::uuid", org_id
        )
        if count >= limit:
            raise HTTPException(402, f"Your plan allows {limit} workflows. Upgrade to add more.")


@router.post("/organizations/{slug}/workflows/from-template", status_code=201)
async def create_from_template(
    slug: str, body: dict[str, str], user: CurrentUserDep, request: Request
) -> dict[str, Any]:
    tpl = workflow_templates.get(body.get("template", ""))
    if tpl is None:
        raise HTTPException(404, "Template not found")
    wf = WorkflowIn(
        name=tpl["name"],
        description=tpl["description"],
        status="draft",
        schedule_cron=tpl.get("schedule_cron"),
        nodes=[NodeIn(**n) for n in tpl["nodes"]],
        edges=[EdgeIn(**e) for e in tpl["edges"]],
    )
    result = await create_workflow(slug, wf, user, request)
    async with user_transaction(user.claims) as conn:
        await conn.execute(
            "update public.workflows set template_slug = $2 where id = $1::uuid", result["id"], tpl["slug"]
        )
    return {**result, "template_slug": tpl["slug"]}


@router.put("/organizations/{slug}/workflows/{workflow_id}")
async def update_workflow(
    slug: str, workflow_id: str, body: WorkflowIn, user: CurrentUserDep, request: Request
) -> dict[str, Any]:
    _validate(body)
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        result = await conn.execute(
            """update public.workflows set name = $3, description = $4, status = $5, schedule_cron = $6, schedule_timezone = $7
               where id = $1::uuid and organization_id = $2::uuid""",
            workflow_id,
            org.id,
            body.name,
            body.description,
            body.status,
            body.schedule_cron,
            body.schedule_timezone,
        )
        if result != "UPDATE 1":
            raise HTTPException(404, "Workflow not found")
        await _write_graph(conn, workflow_id, org.id, body)
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="workflow.updated",
            target_type="workflow",
            target_id=workflow_id,
            request=request,
        )
        return await _detail(conn, workflow_id, org.id)


@router.post("/organizations/{slug}/workflows/{workflow_id}/duplicate", status_code=201)
async def duplicate_workflow(
    slug: str, workflow_id: str, user: CurrentUserDep, request: Request
) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        source = await _detail(conn, workflow_id, org.id)
    copy = WorkflowIn(
        name=f"{source['name']} (copy)"[:120],
        description=source["description"],
        status="draft",
        schedule_cron=source["schedule_cron"],
        schedule_timezone=source["schedule_timezone"],
        nodes=[NodeIn(**n) for n in source["nodes"]],
        edges=[EdgeIn(**e) for e in source["edges"]],
    )
    return await create_workflow(slug, copy, user, request)


@router.delete("/organizations/{slug}/workflows/{workflow_id}", status_code=204)
async def delete_workflow(slug: str, workflow_id: str, user: CurrentUserDep, request: Request) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        result = await conn.execute(
            "delete from public.workflows where id = $1::uuid and organization_id = $2::uuid",
            workflow_id,
            org.id,
        )
        if result != "DELETE 1":
            raise HTTPException(404, "Workflow not found")
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="workflow.deleted",
            target_type="workflow",
            target_id=workflow_id,
            request=request,
        )
    return Response(status_code=204)


@router.post("/organizations/{slug}/workflows/{workflow_id}/run", status_code=201)
async def run_workflow(
    slug: str, workflow_id: str, body: RunIn, user: CurrentUserDep, request: Request
) -> dict[str, str]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        detail = await _detail(conn, workflow_id, org.id)
        error = workflows.validate_graph(detail["nodes"], detail["edges"])
        if error:
            raise HTTPException(422, error)
        async with system_role(conn):
            await ensure_workforce(conn, org.id)
            run_id, root_id = await workflows.create_run(conn, workflow_id, "manual", user.id, body.input)
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="workflow.run",
            target_type="workflow",
            target_id=workflow_id,
            metadata={"run_id": run_id},
            request=request,
        )
    return {"run_id": run_id, "root_id": root_id}
