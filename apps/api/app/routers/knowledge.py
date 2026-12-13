"""Phase 7: Knowledge Center (sources, search, memory)."""

import mimetypes
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field

from app import audit, storage
from app.auth import CurrentUserDep
from app.config import get_settings
from app.db import Connection, system_role, user_transaction
from app.engine.common import enqueue
from app.knowledge import embed
from app.knowledge.search import Scope, search
from app.rbac import OrgContext, OrgRole, load_org

router = APIRouter(tags=["knowledge"])

ScopeName = Literal["organization", "project", "agent", "user"]

SOURCE_SELECT = """
    select s.id::text, s.name, s.kind, s.scope::text as scope, s.mime_type, s.size_bytes, s.source_url, s.status,
           s.error, s.chunk_count, s.embedded, s.created_at, s.project_id::text, p.name as project_name,
           s.agent_id::text, a.name as agent_name, u.email as created_by_email
    from public.knowledge_sources s
    left join public.projects p on p.id = s.project_id
    left join public.agents a on a.id = s.agent_id
    left join public.users u on u.id = s.created_by
"""


async def _storage_limit_mb(conn: Connection, org_id: str) -> int | None:
    value = await conn.fetchval(
        """select (p.limits ->> 'knowledge_storage_mb')::int from public.subscriptions s join public.plans p on p.id = s.plan_id
           where s.organization_id = $1::uuid""",
        org_id,
    )
    return int(value) if value is not None and value >= 0 else None


async def _check_scope(
    conn: Connection, org: OrgContext, scope: str, project_id: str | None, agent_id: str | None
) -> None:
    if scope == "project":
        if not project_id or not await conn.fetchval(
            "select 1 from public.projects where id = $1::uuid and organization_id = $2::uuid",
            project_id,
            org.id,
        ):
            raise HTTPException(422, "Choose a project for project knowledge")
    if scope == "agent":
        if not agent_id or not await conn.fetchval(
            "select 1 from public.agents where id = $1::uuid and organization_id = $2::uuid", agent_id, org.id
        ):
            raise HTTPException(422, "Choose an employee for employee knowledge")
    if scope == "organization":
        org.require(OrgRole.MANAGER)


async def _insert_source(
    conn: Connection,
    org: OrgContext,
    user_id: str,
    *,
    scope: str,
    project_id: str | None,
    agent_id: str | None,
    name: str,
    kind: str,
    mime: str,
    size: int,
    source_url: str | None = None,
    storage_backend: str | None = None,
    storage_path: str | None = None,
) -> str:
    source_id: str = await conn.fetchval(
        """insert into public.knowledge_sources (organization_id, scope, project_id, agent_id, owner_user_id, name, kind,
                                                 mime_type, size_bytes, source_url, storage_backend, storage_path, created_by)
           values ($1::uuid, $2, $3::uuid, $4::uuid, $5::uuid, $6, $7, $8, $9, $10, $11, $12, $13::uuid) returning id::text""",
        org.id,
        scope,
        project_id if scope == "project" else None,
        agent_id if scope == "agent" else None,
        user_id if scope == "user" else None,
        name[:200],
        kind,
        mime,
        size,
        source_url,
        storage_backend,
        storage_path,
        user_id,
    )
    async with system_role(conn):
        await enqueue(conn, "ingest_source", {"source_id": source_id}, org.id)
    return source_id


@router.get("/organizations/{slug}/knowledge/sources")
async def list_sources(slug: str, user: CurrentUserDep) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            SOURCE_SELECT + " where s.organization_id = $1::uuid order by s.created_at desc", org.id
        )
        used = await conn.fetchval(
            "select coalesce(sum(size_bytes), 0) from public.knowledge_sources where organization_id = $1::uuid",
            org.id,
        )
        limit = await _storage_limit_mb(conn, org.id)
    return {
        "items": [dict(r) for r in rows],
        "storage_bytes": int(used),
        "storage_limit_mb": limit,
        "semantic_search": embed.available(),
    }


@router.post("/organizations/{slug}/knowledge/upload", status_code=201)
async def upload(
    slug: str,
    user: CurrentUserDep,
    request: Request,
    file: Annotated[UploadFile, File()],
    scope: Annotated[ScopeName, Form()] = "organization",
    project_id: Annotated[str | None, Form()] = None,
    agent_id: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    settings = get_settings()
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Files can be up to {settings.max_upload_mb} MB")
    if not data:
        raise HTTPException(422, "The file is empty")
    name = (file.filename or "upload").replace("/", "_")[:200]
    mime = file.content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        await _check_scope(conn, org, scope, project_id, agent_id)
        limit = await _storage_limit_mb(conn, org.id)
        if limit is not None:
            used = await conn.fetchval(
                "select coalesce(sum(size_bytes), 0) from public.knowledge_sources where organization_id = $1::uuid",
                org.id,
            )
            if used + len(data) > limit * 1024 * 1024:
                raise HTTPException(402, f"Your plan includes {limit} MB of knowledge storage.")
        path = storage.new_path(org.id, name)
        async with system_role(conn):
            which = await storage.put(conn, org.id, path, data, mime)
        source_id = await _insert_source(
            conn,
            org,
            user.id,
            scope=scope,
            project_id=project_id,
            agent_id=agent_id,
            name=name,
            kind="file",
            mime=mime,
            size=len(data),
            storage_backend=which,
            storage_path=path,
        )
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="knowledge.uploaded",
            target_type="knowledge_source",
            target_id=source_id,
            metadata={"name": name, "scope": scope},
            request=request,
        )
        row = await conn.fetchrow(SOURCE_SELECT + " where s.id = $1::uuid", source_id)
    return dict(row) if row else {}


class TextSourceIn(BaseModel):
    kind: Literal["text", "url"]
    name: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=500_000)
    url: str = Field(default="", max_length=2000)
    scope: ScopeName = "organization"
    project_id: str | None = None
    agent_id: str | None = None


@router.post("/organizations/{slug}/knowledge/sources", status_code=201)
async def add_text_source(
    slug: str, body: TextSourceIn, user: CurrentUserDep, request: Request
) -> dict[str, Any]:
    if body.kind == "text" and not body.content.strip():
        raise HTTPException(422, "Add some text")
    if body.kind == "url" and not body.url.startswith(("http://", "https://")):
        raise HTTPException(422, "Enter an http(s) URL")
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        await _check_scope(conn, org, body.scope, body.project_id, body.agent_id)
        if body.kind == "text":
            data = body.content.encode()
            name = body.name.strip() or body.content.strip().split("\n")[0][:80]
            path = storage.new_path(org.id, f"{name}.md")
            async with system_role(conn):
                which = await storage.put(conn, org.id, path, data, "text/markdown")
            source_id = await _insert_source(
                conn,
                org,
                user.id,
                scope=body.scope,
                project_id=body.project_id,
                agent_id=body.agent_id,
                name=name,
                kind="text",
                mime="text/markdown",
                size=len(data),
                storage_backend=which,
                storage_path=path,
            )
        else:
            source_id = await _insert_source(
                conn,
                org,
                user.id,
                scope=body.scope,
                project_id=body.project_id,
                agent_id=body.agent_id,
                name=body.name.strip() or body.url,
                kind="url",
                mime="text/html",
                size=0,
                source_url=body.url,
            )
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="knowledge.added",
            target_type="knowledge_source",
            target_id=source_id,
            metadata={"kind": body.kind, "scope": body.scope},
            request=request,
        )
        row = await conn.fetchrow(SOURCE_SELECT + " where s.id = $1::uuid", source_id)
    return dict(row) if row else {}


@router.get("/organizations/{slug}/knowledge/sources/{source_id}")
async def get_source(slug: str, source_id: str, user: CurrentUserDep) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        row = await conn.fetchrow(
            SOURCE_SELECT + " where s.id = $1::uuid and s.organization_id = $2::uuid", source_id, org.id
        )
        if row is None:
            raise HTTPException(404, "Source not found")
        chunks = await conn.fetch(
            "select ord, content from public.knowledge_chunks where source_id = $1::uuid order by ord limit 50",
            source_id,
        )
    return {**dict(row), "chunks": [dict(c) for c in chunks]}


@router.post("/organizations/{slug}/knowledge/sources/{source_id}/reprocess", status_code=204)
async def reprocess(slug: str, source_id: str, user: CurrentUserDep) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.EMPLOYEE)
        if not await conn.fetchval(
            "select 1 from public.knowledge_sources where id = $1::uuid and organization_id = $2::uuid",
            source_id,
            org.id,
        ):
            raise HTTPException(404, "Source not found")
        async with system_role(conn):
            await conn.execute(
                "update public.knowledge_sources set status = 'pending', error = null where id = $1::uuid",
                source_id,
            )
            await enqueue(conn, "ingest_source", {"source_id": source_id}, org.id)
    return Response(status_code=204)


@router.delete("/organizations/{slug}/knowledge/sources/{source_id}", status_code=204)
async def delete_source(slug: str, source_id: str, user: CurrentUserDep, request: Request) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        row = await conn.fetchrow(
            "delete from public.knowledge_sources where id = $1::uuid and organization_id = $2::uuid "
            "returning name, storage_backend, storage_path",
            source_id,
            org.id,
        )
        if row is None:
            raise HTTPException(404, "Source not found or you cannot delete it")
        if row["storage_path"]:
            async with system_role(conn):
                await storage.remove(conn, row["storage_backend"], row["storage_path"])
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="knowledge.deleted",
            target_type="knowledge_source",
            target_id=source_id,
            metadata={"name": row["name"]},
            request=request,
        )
    return Response(status_code=204)


@router.get("/organizations/{slug}/knowledge/search")
async def search_knowledge(
    slug: str,
    user: CurrentUserDep,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    project_id: str | None = None,
) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        # Runs as the user, so RLS also hides other people's personal sources.
        return await search(
            conn,
            Scope(
                organization_id=org.id,
                scopes=["organization", "project", "user"] if project_id else ["organization", "user"],
                project_id=project_id,
                user_id=user.id,
            ),
            q,
            limit=10,
        )


@router.get("/organizations/{slug}/memory")
async def list_memory(slug: str, user: CurrentUserDep) -> list[dict[str, Any]]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            """select m.id::text, m.scope, m.content, m.created_at, a.name as agent_name, p.name as project_name
               from public.memory_records m left join public.agents a on a.id = m.created_by_agent
               left join public.projects p on p.id = m.project_id
               where m.organization_id = $1::uuid order by m.created_at desc limit 200""",
            org.id,
        )
    return [dict(r) for r in rows]


@router.delete("/organizations/{slug}/memory/{memory_id}", status_code=204)
async def delete_memory(slug: str, memory_id: str, user: CurrentUserDep) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.MANAGER)
        result = await conn.execute(
            "delete from public.memory_records where id = $1::uuid and organization_id = $2::uuid",
            memory_id,
            org.id,
        )
    if result != "DELETE 1":
        raise HTTPException(404, "Memory not found")
    return Response(status_code=204)
