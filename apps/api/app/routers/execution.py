"""Phase 4: objectives, tasks, approvals, live activity, deliverables, notifications, analytics, projects."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import audit, storage
from app.auth import CurrentUserDep
from app.db import system_role, user_transaction
from app.engine import commander
from app.engine.agents import ensure_workforce
from app.engine.common import enqueue, log
from app.rbac import OrgRole, load_org
from app.routers.deps import jsonish, row_dict

router = APIRouter(tags=["execution"])


# --- Projects ----------------------------------------------------------------


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)


@router.get("/organizations/{slug}/projects")
async def list_projects(slug: str, user: CurrentUserDep) -> list[dict[str, Any]]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            """select p.id::text, p.name, p.description, p.status, p.created_at,
                 (select count(*) from public.tasks t where t.project_id = p.id and t.kind = 'objective')::int as objectives,
                 (select count(*) from public.generated_files f where f.project_id = p.id)::int as files
               from public.projects p where p.organization_id = $1::uuid order by p.created_at desc""",
            org.id,
        )
    return [dict(r) for r in rows]


@router.post("/organizations/{slug}/projects", status_code=201)
async def create_project(slug: str, body: ProjectIn, user: CurrentUserDep) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        row = await conn.fetchrow(
            """insert into public.projects (organization_id, name, description, created_by)
               values ($1::uuid, $2, $3, $4::uuid) returning id::text, name, description, status, created_at""",
            org.id,
            body.name,
            body.description,
            user.id,
        )
    assert row is not None
    return {**dict(row), "objectives": 0, "files": 0}


@router.patch("/organizations/{slug}/projects/{project_id}")
async def update_project(
    slug: str, project_id: str, body: dict[str, str], user: CurrentUserDep
) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        row = await conn.fetchrow(
            """update public.projects set name = coalesce($3, name), description = coalesce($4, description),
                 status = coalesce($5, status) where id = $1::uuid and organization_id = $2::uuid
               returning id::text, name, description, status, created_at""",
            project_id,
            org.id,
            body.get("name"),
            body.get("description"),
            body.get("status"),
        )
    if row is None:
        raise HTTPException(404, "Project not found")
    return dict(row)


# --- Objectives --------------------------------------------------------------


class ObjectiveIn(BaseModel):
    prompt: str = Field(min_length=5, max_length=8000)
    project_id: str | None = None
    via: Literal["text", "voice"] = "text"


OBJECTIVE_SELECT = """
    select t.id::text, t.title, t.description as prompt, t.status::text, t.created_at, t.started_at, t.completed_at,
           t.error, t.output_text, t.project_id::text, p.name as project_name, u.email as created_by_email,
           (select count(*) from public.tasks s where s.parent_id = t.id and s.kind = 'step')::int as step_count,
           (select count(*) from public.tasks s where s.parent_id = t.id and s.status = 'completed')::int as done_count,
           (select count(*) from public.tasks s where s.parent_id = t.id)::int as subtask_count,
           (select coalesce(sum(s.tokens_used), 0) from public.tasks s where s.parent_id = t.id or s.id = t.id)::int as tokens
    from public.tasks t
    left join public.projects p on p.id = t.project_id
    left join public.users u on u.id = t.created_by
"""


@router.post("/organizations/{slug}/objectives", status_code=201)
async def create_objective(
    slug: str, body: ObjectiveIn, user: CurrentUserDep, request: Request
) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        limit = await conn.fetchval(
            """select (p.limits ->> 'monthly_tasks')::int from public.subscriptions s join public.plans p on p.id = s.plan_id
               where s.organization_id = $1::uuid""",
            org.id,
        )
        if limit is not None and limit >= 0:
            start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            used = await conn.fetchval(
                "select count(*) from public.tasks where organization_id = $1::uuid "
                "and kind = 'objective' and created_at >= $2",
                org.id,
                start,
            )
            if used >= limit:
                raise HTTPException(402, f"Your plan allows {limit} objectives per month.")
        async with system_role(conn):
            await ensure_workforce(conn, org.id)
            commander_id = await conn.fetchval(
                "select id::text from public.agents where organization_id = $1::uuid and template_slug = 'commander' and is_system",
                org.id,
            )
        root_id = await conn.fetchval(
            """insert into public.tasks (organization_id, project_id, kind, title, description, agent_id, status, created_by, input)
               values ($1::uuid, $2::uuid, 'objective', $3, $4, $5::uuid, 'pending', $6::uuid, $7::jsonb) returning id::text""",
            org.id,
            body.project_id,
            body.prompt.strip().split("\n")[0][:120],
            body.prompt.strip(),
            commander_id,
            user.id,
            json.dumps({"via": body.via}),
        )
        async with system_role(conn):
            await enqueue(conn, "plan", {"root_id": root_id}, org.id)
            await log(
                conn,
                organization_id=org.id,
                root_task_id=root_id,
                task_id=root_id,
                event="objective.received",
                message=f"Objective received from {user.email}.",
            )
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="objective.created",
            target_type="task",
            target_id=root_id,
            request=request,
        )
        row = await conn.fetchrow(OBJECTIVE_SELECT + " where t.id = $1::uuid", root_id)
    return dict(row) if row else {}


@router.get("/organizations/{slug}/objectives")
async def list_objectives(
    slug: str, user: CurrentUserDep, status: str | None = None, project_id: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            OBJECTIVE_SELECT
            + """ where t.organization_id = $1::uuid and t.kind = 'objective'
              and ($2::text is null or t.status::text = $2) and ($3::uuid is null or t.project_id = $3::uuid)
              order by t.created_at desc limit $4""",
            org.id,
            status,
            project_id,
            max(1, min(limit, 200)),
        )
    return [dict(r) for r in rows]


@router.get("/organizations/{slug}/objectives/{root_id}")
async def get_objective(slug: str, root_id: str, user: CurrentUserDep) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        root = await conn.fetchrow(
            OBJECTIVE_SELECT + " where t.id = $1::uuid and t.organization_id = $2::uuid "
            "and t.kind = 'objective'",
            root_id,
            org.id,
        )
        if root is None:
            raise HTTPException(404, "Objective not found")
        plan = jsonish(await conn.fetchval("select output from public.tasks where id = $1::uuid", root_id))
        tasks = await conn.fetch(
            """select t.id::text, t.kind::text, t.plan_key, t.title, t.description, t.expected_output, t.status::text,
                      t.output_text, t.output, t.error, t.attempts, t.tokens_used, t.started_at, t.completed_at, t.created_at,
                      t.agent_id::text, a.name as agent_name, a.department::text as department, a.avatar,
                      coalesce((select array_agg(d.depends_on_id::text) from public.task_dependencies d where d.task_id = t.id), '{}') as depends_on
               from public.tasks t left join public.agents a on a.id = t.agent_id
               where t.parent_id = $1::uuid order by t.created_at""",
            root_id,
        )
        files = await conn.fetch(
            """select f.id::text, f.name, f.mime_type, f.size_bytes, f.created_at, f.task_id::text, a.name as agent_name
               from public.generated_files f left join public.agents a on a.id = f.agent_id
               where f.root_task_id = $1::uuid order by f.created_at""",
            root_id,
        )
        approvals = await conn.fetch(
            """select r.id::text, r.task_id::text, r.tool_name, r.summary, r.access::text, r.status, r.tool_input,
                      r.created_at, r.decided_at, u.email as decided_by_email, a.name as agent_name
               from public.approval_requests r left join public.users u on u.id = r.decided_by
               left join public.agents a on a.id = r.agent_id
               where r.task_id in (select id from public.tasks where parent_id = $1::uuid) order by r.created_at""",
            root_id,
        )
        logs = await conn.fetch(
            """select l.id, l.task_id::text, l.level, l.event, l.message, l.data, l.created_at, a.name as agent_name
               from public.execution_logs l left join public.agents a on a.id = l.agent_id
               where l.root_task_id = $1::uuid order by l.id""",
            root_id,
        )
    return {
        **dict(root),
        "plan": (plan or {}).get("plan") if isinstance(plan, dict) else None,
        "model": (plan or {}).get("model") if isinstance(plan, dict) else None,
        "model_id": (plan or {}).get("model_id") if isinstance(plan, dict) else None,
        "tasks": [row_dict(t, ("output",)) for t in tasks],
        "files": [dict(f) for f in files],
        "approvals": [row_dict(a, ("tool_input",)) for a in approvals],
        "logs": [row_dict(entry, ("data",)) for entry in logs],
    }


@router.post("/organizations/{slug}/objectives/{root_id}/cancel", status_code=204)
async def cancel(slug: str, root_id: str, user: CurrentUserDep, request: Request) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        exists = await conn.fetchval(
            "select 1 from public.tasks where id = $1::uuid and organization_id = $2::uuid "
            "and kind = 'objective'",
            root_id,
            org.id,
        )
        if not exists:
            raise HTTPException(404, "Objective not found")
        async with system_role(conn):
            await commander.cancel_objective(conn, root_id, org.id, user.email)
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="objective.cancelled",
            target_type="task",
            target_id=root_id,
            request=request,
        )
    return Response(status_code=204)


@router.get("/organizations/{slug}/objectives/{root_id}/events")
async def objective_events(
    slug: str, root_id: str, user: CurrentUserDep, after: int = 0
) -> StreamingResponse:
    """Server-Sent Events: execution log entries and status changes as they happen."""
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        if not await conn.fetchval(
            "select 1 from public.tasks where id = $1::uuid and organization_id = $2::uuid", root_id, org.id
        ):
            raise HTTPException(404, "Objective not found")

    async def stream() -> AsyncIterator[str]:
        cursor = after
        deadline = asyncio.get_running_loop().time() + 600
        last_state = ""
        while asyncio.get_running_loop().time() < deadline:
            async with user_transaction(user.claims) as conn:
                rows = await conn.fetch(
                    """select l.id, l.task_id::text, l.level, l.event, l.message, l.data, l.created_at, a.name as agent_name
                       from public.execution_logs l left join public.agents a on a.id = l.agent_id
                       where l.root_task_id = $1::uuid and l.id > $2 order by l.id limit 200""",
                    root_id,
                    cursor,
                )
                states = await conn.fetch(
                    "select id::text, status::text from public.tasks where id = $1::uuid or parent_id = $1::uuid",
                    root_id,
                )
            for r in rows:
                cursor = r["id"]
                yield f"id: {r['id']}\nevent: log\ndata: {json.dumps(row_dict(r, ('data',)), default=str)}\n\n"
            snapshot = json.dumps({s["id"]: s["status"] for s in states})
            if snapshot != last_state:
                last_state = snapshot
                yield f"event: status\ndata: {snapshot}\n\n"
            root_status = next((s["status"] for s in states if s["id"] == root_id), None)
            if root_status in ("completed", "failed", "cancelled") and not rows:
                yield "event: done\ndata: {}\n\n"
                return
            yield ": keep-alive\n\n"
            await asyncio.sleep(1.0)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- Tasks -------------------------------------------------------------------


@router.get("/organizations/{slug}/tasks")
async def list_tasks(
    slug: str, user: CurrentUserDep, status: str | None = None, agent_id: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            """select t.id::text, t.parent_id::text as root_id, t.kind::text, t.title, t.status::text, t.attempts,
                      t.tokens_used, t.error, t.created_at, t.started_at, t.completed_at, a.name as agent_name,
                      a.department::text as department, r.title as objective_title
               from public.tasks t left join public.agents a on a.id = t.agent_id
               left join public.tasks r on r.id = t.parent_id
               where t.organization_id = $1::uuid and t.kind <> 'objective'
                 and ($2::text is null or t.status::text = $2) and ($3::uuid is null or t.agent_id = $3::uuid)
               order by t.created_at desc limit $4""",
            org.id,
            status,
            agent_id,
            max(1, min(limit, 500)),
        )
    return [dict(r) for r in rows]


# --- Approvals ---------------------------------------------------------------


class Decision(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=1000)


@router.get("/organizations/{slug}/approvals")
async def list_approvals(slug: str, user: CurrentUserDep, status: str = "pending") -> list[dict[str, Any]]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            """select r.id::text, r.task_id::text, t.parent_id::text as root_id, t.title as task_title, r.tool_name,
                      r.summary, r.access::text, r.status, r.tool_input, r.created_at, r.decided_at, r.decision_note,
                      u.email as decided_by_email, a.name as agent_name
               from public.approval_requests r left join public.tasks t on t.id = r.task_id
               left join public.users u on u.id = r.decided_by left join public.agents a on a.id = r.agent_id
               where r.organization_id = $1::uuid and ($2 = 'all' or r.status = $2)
               order by r.created_at desc limit 200""",
            org.id,
            status,
        )
    return [row_dict(r, ("tool_input",)) for r in rows]


@router.post("/organizations/{slug}/approvals/{approval_id}/decision")
async def decide(
    slug: str, approval_id: str, body: Decision, user: CurrentUserDep, request: Request
) -> dict[str, str]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        row = await conn.fetchrow(
            """update public.approval_requests set status = $3, decided_by = $4::uuid, decided_at = now(), decision_note = $5
               where id = $1::uuid and organization_id = $2::uuid and status = 'pending'
               returning task_id::text, execution_id::text""",
            approval_id,
            org.id,
            body.decision,
            user.id,
            body.note or None,
        )
        if row is None:
            raise HTTPException(409, "This request was already decided or no longer exists")
        remaining = await conn.fetchval(
            """select count(*) from public.approval_requests where status = 'pending'
               and (execution_id = $1::uuid or ($1::uuid is null and task_id = $2::uuid))""",
            row["execution_id"],
            row["task_id"],
        )
        if remaining == 0:
            await conn.execute(
                "update public.tasks set status = 'assigned' where id = $1::uuid and status = 'waiting_for_approval'",
                row["task_id"],
            )
            # Deterministic workflow nodes (approval gates, API calls) resume in the workflow engine;
            # agent tasks resume their paused tool loop.
            job = "workflow_node" if row["execution_id"] is None else "resume_task"
            async with system_role(conn):
                await enqueue(conn, job, {"task_id": row["task_id"]}, org.id)
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action=f"approval.{body.decision}",
            target_type="approval",
            target_id=approval_id,
            metadata={"note": body.note},
            request=request,
        )
    return {"status": body.decision}


# --- Live activity -----------------------------------------------------------


@router.get("/organizations/{slug}/activity")
async def activity(slug: str, user: CurrentUserDep, limit: int = 100) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        agents = await conn.fetch(
            """select a.id::text, a.name, a.department::text, a.designation, a.avatar, a.model, a.is_active,
                      cur.id::text as task_id, cur.title as task_title, cur.status::text as task_status,
                      cur.started_at, cur.parent_id::text as root_id, cur.tokens_used,
                      (select l.message from public.execution_logs l where l.task_id = cur.id order by l.id desc limit 1) as last_activity,
                      (select count(*) from public.execution_logs l2 where l2.task_id = cur.id and l2.event = 'tool.called')::int as tool_calls
               from public.agents a
               left join lateral (
                 select t.* from public.tasks t where t.agent_id = a.id and t.status in ('running','waiting_for_approval','assigned')
                 order by t.started_at desc nulls last limit 1) cur on true
               where a.organization_id = $1::uuid and a.is_active
               order by (cur.id is null), a.name""",
            org.id,
        )
        logs = await conn.fetch(
            """select l.id, l.root_task_id::text as root_id, l.task_id::text, l.level, l.event, l.message, l.created_at,
                      a.name as agent_name
               from public.execution_logs l left join public.agents a on a.id = l.agent_id
               where l.organization_id = $1::uuid order by l.id desc limit $2""",
            org.id,
            max(1, min(limit, 300)),
        )
    return {"agents": [dict(a) for a in agents], "timeline": [dict(entry) for entry in logs]}


# --- Deliverables ------------------------------------------------------------


@router.get("/organizations/{slug}/files")
async def list_files(
    slug: str, user: CurrentUserDep, project_id: str | None = None, q: str | None = None
) -> list[dict[str, Any]]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            """select f.id::text, f.name, f.mime_type, f.size_bytes, f.created_at, f.task_id::text, f.root_task_id::text as root_id,
                      t.title as task_title, r.title as objective_title, a.name as agent_name, p.name as project_name
               from public.generated_files f left join public.tasks t on t.id = f.task_id
               left join public.tasks r on r.id = f.root_task_id left join public.agents a on a.id = f.agent_id
               left join public.projects p on p.id = f.project_id
               where f.organization_id = $1::uuid and ($2::uuid is null or f.project_id = $2::uuid)
                 and ($3::text is null or f.name ilike '%' || $3 || '%')
               order by f.created_at desc limit 500""",
            org.id,
            project_id,
            q,
        )
    return [dict(r) for r in rows]


@router.get("/organizations/{slug}/files/{file_id}/download")
async def download_file(slug: str, file_id: str, user: CurrentUserDep, inline: bool = False) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        row = await conn.fetchrow(
            "select name, mime_type, storage_backend, storage_path from public.generated_files "
            "where id = $1::uuid and organization_id = $2::uuid",
            file_id,
            org.id,
        )
        if row is None:
            raise HTTPException(404, "File not found")
        async with system_role(conn):
            data = await storage.get(conn, row["storage_backend"], row["storage_path"])
    disposition = "inline" if inline else "attachment"
    safe = row["name"].replace('"', "")
    return Response(
        content=data,
        media_type=row["mime_type"],
        headers={
            "Content-Disposition": f'{disposition}; filename="{safe}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )


@router.patch("/organizations/{slug}/files/{file_id}")
async def rename_file(slug: str, file_id: str, body: dict[str, str], user: CurrentUserDep) -> dict[str, str]:
    name = (body.get("name") or "").strip()
    if not 1 <= len(name) <= 200:
        raise HTTPException(422, "Name must be 1 to 200 characters")
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        result = await conn.execute(
            "update public.generated_files set name = $3 where id = $1::uuid and organization_id = $2::uuid",
            file_id,
            org.id,
            name,
        )
    if result != "UPDATE 1":
        raise HTTPException(404, "File not found")
    return {"name": name}


@router.delete("/organizations/{slug}/files/{file_id}", status_code=204)
async def delete_file(slug: str, file_id: str, user: CurrentUserDep, request: Request) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        row = await conn.fetchrow(
            "delete from public.generated_files where id = $1::uuid and organization_id = $2::uuid "
            "returning storage_backend, storage_path, name",
            file_id,
            org.id,
        )
        if row is None:
            raise HTTPException(404, "File not found")
        async with system_role(conn):
            await storage.remove(conn, row["storage_backend"], row["storage_path"])
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="file.deleted",
            target_type="file",
            target_id=file_id,
            metadata={"name": row["name"]},
            request=request,
        )
    return Response(status_code=204)


# --- Notifications -----------------------------------------------------------


@router.get("/organizations/{slug}/notifications")
async def list_notifications(slug: str, user: CurrentUserDep, limit: int = 50) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            """select id::text, kind, title, body, link, created_at, ($2::uuid = any(read_by)) as read
               from public.notifications where organization_id = $1::uuid order by created_at desc limit $3""",
            org.id,
            user.id,
            max(1, min(limit, 200)),
        )
        unread = await conn.fetchval(
            "select count(*) from public.notifications where organization_id = $1::uuid and not ($2::uuid = any(read_by))",
            org.id,
            user.id,
        )
    return {"items": [dict(r) for r in rows], "unread": unread}


@router.post("/organizations/{slug}/notifications/read", status_code=204)
async def mark_read(slug: str, user: CurrentUserDep, body: dict[str, list[str]] | None = None) -> Response:
    ids = (body or {}).get("ids")
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        await conn.execute(
            """update public.notifications set read_by = array_append(read_by, $2::uuid)
               where organization_id = $1::uuid and not ($2::uuid = any(read_by))
                 and ($3::uuid[] is null or id = any($3::uuid[]))""",
            org.id,
            user.id,
            ids,
        )
    return Response(status_code=204)


# --- Analytics ---------------------------------------------------------------


@router.get("/organizations/{slug}/analytics")
async def analytics(
    slug: str,
    user: CurrentUserDep,
    days: int = Query(default=30, ge=1, le=365),
    department: str | None = None,
    project_id: str | None = None,
    agent_id: str | None = None,
) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=days)
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        args = (org.id, since, department, project_id, agent_id)
        task_filter = """t.organization_id = $1::uuid and t.created_at >= $2 and t.kind <> 'objective'
              and ($3::text is null or a.department::text = $3) and ($4::uuid is null or t.project_id = $4::uuid)
              and ($5::uuid is null or t.agent_id = $5::uuid)"""
        totals = await conn.fetchrow(
            f"""select count(*)::int as total,
                   count(*) filter (where t.status = 'completed')::int as completed,
                   count(*) filter (where t.status = 'failed')::int as failed,
                   count(*) filter (where t.status in ('running','assigned','pending','waiting_for_approval'))::int as active,
                   avg(extract(epoch from (t.completed_at - t.started_at))) filter (where t.status = 'completed') as avg_seconds
                from public.tasks t left join public.agents a on a.id = t.agent_id where {task_filter}""",
            *args,
        )
        usage_filter = """u.organization_id = $1::uuid and u.created_at >= $2
              and ($3::text is null or a.department::text = $3)
              and ($4::uuid is null or t.project_id = $4::uuid) and ($5::uuid is null or u.agent_id = $5::uuid)"""
        usage = await conn.fetchrow(
            f"""select coalesce(sum(u.input_tokens),0)::bigint as input_tokens, coalesce(sum(u.output_tokens),0)::bigint as output_tokens,
                   sum(u.estimated_cost_usd) as estimated_cost, count(*) filter (where u.estimated_cost_usd is null)::int as unpriced_calls,
                   coalesce(sum(u.web_searches),0)::int as web_searches
                from public.usage_records u left join public.agents a on a.id = u.agent_id
                left join public.tasks t on t.id = u.task_id where {usage_filter}""",
            *args,
        )
        daily = await conn.fetch(
            f"""select date_trunc('day', t.created_at)::date as day, count(*)::int as tasks,
                   count(*) filter (where t.status = 'completed')::int as completed,
                   count(*) filter (where t.status = 'failed')::int as failed
                from public.tasks t left join public.agents a on a.id = t.agent_id where {task_filter}
                group by 1 order by 1""",
            *args,
        )
        daily_tokens = await conn.fetch(
            f"""select date_trunc('day', u.created_at)::date as day, sum(u.input_tokens + u.output_tokens)::bigint as tokens
                from public.usage_records u left join public.agents a on a.id = u.agent_id
                left join public.tasks t on t.id = u.task_id where {usage_filter} group by 1 order by 1""",
            *args,
        )
        departments = await conn.fetch(
            f"""select coalesce(a.department::text, 'unassigned') as department, count(*)::int as tasks,
                   count(*) filter (where t.status = 'completed')::int as completed
                from public.tasks t left join public.agents a on a.id = t.agent_id where {task_filter}
                group by 1 order by 2 desc""",
            *args,
        )
        agents = await conn.fetch(
            f"""select a.id::text, a.name, a.department::text, count(*)::int as tasks,
                   count(*) filter (where t.status = 'completed')::int as completed,
                   count(*) filter (where t.status = 'failed')::int as failed,
                   coalesce(sum(t.tokens_used),0)::bigint as tokens,
                   avg(extract(epoch from (t.completed_at - t.started_at))) filter (where t.status = 'completed') as avg_seconds
                from public.tasks t join public.agents a on a.id = t.agent_id where {task_filter}
                group by a.id order by 4 desc limit 50""",
            *args,
        )
        workforce = await conn.fetchrow(
            """select count(*) filter (where not is_system)::int as employees,
                      count(*) filter (where not is_system and is_active)::int as active
               from public.agents where organization_id = $1::uuid""",
            org.id,
        )
        objectives = await conn.fetchrow(
            """select count(*)::int as total, count(*) filter (where status = 'completed')::int as completed
               from public.tasks where organization_id = $1::uuid and kind = 'objective' and created_at >= $2""",
            org.id,
            since,
        )
    total = totals["total"] or 0
    finished = (totals["completed"] or 0) + (totals["failed"] or 0)
    return {
        "range_days": days,
        "workforce": dict(workforce) if workforce else {},
        "objectives": dict(objectives) if objectives else {},
        "tasks": {
            **dict(totals),
            "avg_seconds": float(totals["avg_seconds"]) if totals["avg_seconds"] else None,
            "success_rate": (totals["completed"] / finished) if finished else None,
            "total": total,
        },
        "usage": {
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "estimated_cost_usd": float(usage["estimated_cost"])
            if usage["estimated_cost"] is not None
            else None,
            "unpriced_calls": usage["unpriced_calls"],
            "web_searches": usage["web_searches"],
            "cost_is_estimate": True,
        },
        "daily": [
            {"day": str(r["day"]), "tasks": r["tasks"], "completed": r["completed"], "failed": r["failed"]}
            for r in daily
        ],
        "daily_tokens": [{"day": str(r["day"]), "tokens": r["tokens"]} for r in daily_tokens],
        "departments": [dict(r) for r in departments],
        "agents": [
            {**dict(r), "avg_seconds": float(r["avg_seconds"]) if r["avg_seconds"] else None} for r in agents
        ],
    }
