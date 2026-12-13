"""File storage: Supabase Storage in production, a Postgres table in development."""

import uuid

import httpx

from app.config import get_settings
from app.db import Connection


def new_path(organization_id: str, filename: str) -> str:
    safe = "".join(c if c.isalnum() or c in "._-" else "-" for c in filename)[:120] or "file"
    return f"{organization_id}/{uuid.uuid4()}/{safe}"


def _supabase() -> tuple[str, dict[str, str]]:
    s = get_settings()
    base = f"{s.supabase_url.rstrip('/')}/storage/v1/object/{s.storage_bucket}"
    return base, {
        "Authorization": f"Bearer {s.supabase_service_role_key}",
        "apikey": s.supabase_service_role_key,
    }


def backend() -> str:
    s = get_settings()
    return "supabase" if s.storage_backend == "supabase" and s.supabase_service_role_key else "database"


async def put(conn: Connection, organization_id: str, path: str, data: bytes, mime: str) -> str:
    which = backend()
    if which == "supabase":
        base, headers = _supabase()
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{base}/{path}", content=data, headers={**headers, "Content-Type": mime, "x-upsert": "true"}
            )
            resp.raise_for_status()
    else:
        await conn.execute(
            "insert into public.file_blobs (path, organization_id, content) values ($1, $2::uuid, $3)",
            path,
            organization_id,
            data,
        )
    return which


async def get(conn: Connection, which: str, path: str) -> bytes:
    if which == "supabase":
        base, headers = _supabase()
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.get(f"{base}/{path}", headers=headers)
            resp.raise_for_status()
            return resp.content
    data = await conn.fetchval("select content from public.file_blobs where path = $1", path)
    if data is None:
        raise FileNotFoundError(path)
    return bytes(data)


async def remove(conn: Connection, which: str, path: str) -> None:
    if which == "supabase":
        base, headers = _supabase()
        async with httpx.AsyncClient(timeout=60) as client:
            await client.delete(f"{base}/{path}", headers=headers)
    else:
        await conn.execute("delete from public.file_blobs where path = $1", path)


async def save_generated_file(
    conn: Connection,
    *,
    organization_id: str,
    name: str,
    mime: str,
    data: bytes,
    task_id: str | None = None,
    root_task_id: str | None = None,
    project_id: str | None = None,
    agent_id: str | None = None,
) -> str:
    path = new_path(organization_id, name)
    which = await put(conn, organization_id, path, data, mime)
    file_id: str = await conn.fetchval(
        """
        insert into public.generated_files
          (organization_id, task_id, root_task_id, project_id, agent_id, name, mime_type, size_bytes,
           storage_backend, storage_path)
        values ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::uuid, $6, $7, $8, $9, $10)
        returning id::text
        """,
        organization_id,
        task_id,
        root_task_id,
        project_id,
        agent_id,
        name[:200],
        mime,
        len(data),
        which,
        path,
    )
    return file_id
