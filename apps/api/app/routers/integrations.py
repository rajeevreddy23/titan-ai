"""Phase 9: Integrations (connect, test, disconnect, OAuth, activity history)."""

import json
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app import audit
from app.auth import CurrentUserDep
from app.config import get_settings
from app.db import Connection, get_pool, system_role, user_transaction
from app.integrations import crypto, service
from app.integrations.providers import PROVIDERS, IntegrationError, Provider, split_fields
from app.rbac import OrgRole, load_org

router = APIRouter(tags=["integrations"])

CONNECTION_SELECT = """
    select i.id::text, i.provider, i.label, i.status, i.account, i.config, i.scopes, i.last_error, i.last_used_at,
           i.created_at, i.updated_at, u.email as connected_by_email
    from public.integrations i left join public.users u on u.id = i.connected_by
"""


class ConnectIn(BaseModel):
    label: str | None = Field(default=None, max_length=60)
    values: dict[str, str] = Field(default_factory=dict)


class OAuthStartIn(BaseModel):
    label: str | None = Field(default=None, max_length=60)


def _provider(slug: str) -> Provider:
    p = PROVIDERS.get(slug)
    if p is None:
        raise HTTPException(status_code=404, detail="Unknown integration")
    return p


def _connection(row: Any) -> dict[str, Any]:
    d = dict(row)
    d["config"] = d["config"] if isinstance(d["config"], dict) else json.loads(d["config"] or "{}")
    return d


async def _check_limit(conn: Connection, org_id: str, provider: str, label: str) -> None:
    limit = await conn.fetchval(
        """select (p.limits ->> 'integrations')::int from public.subscriptions s join public.plans p on p.id = s.plan_id
           where s.organization_id = $1::uuid""",
        org_id,
    )
    if limit is None or limit < 0:
        return
    used = await conn.fetchval(
        """select count(*) from public.integrations where organization_id = $1::uuid
             and not (provider = $2 and label = $3)""",
        org_id,
        provider,
        label,
    )
    if used >= limit:
        raise HTTPException(
            status_code=402, detail=f"Your plan allows {limit} integrations. Upgrade to connect more."
        )


@router.get("/integrations/providers")
async def providers(user: CurrentUserDep) -> list[dict[str, Any]]:
    return [p.public() for p in PROVIDERS.values()]


@router.get("/organizations/{slug}/integrations")
async def list_integrations(slug: str, user: CurrentUserDep) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            CONNECTION_SELECT + " where i.organization_id = $1::uuid order by i.created_at", org.id
        )
    return {
        "providers": [p.public() for p in PROVIDERS.values()],
        "connections": [_connection(r) for r in rows],
        "encryption_ready": crypto.available(),
        "can_manage": org.role in (OrgRole.OWNER, OrgRole.ADMIN),
        "oauth_redirect_uri": service.redirect_uri(),
    }


@router.get("/organizations/{slug}/integrations/activity")
async def activity(
    slug: str, user: CurrentUserDep, limit: int = Query(100, ge=1, le=500)
) -> list[dict[str, Any]]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            """select a.id::text, a.provider, a.action, a.access, a.status, a.detail, a.created_at,
                      i.label, ag.name as agent_name, u.email as user_email, a.task_id::text,
                      coalesce(t.parent_id, t.id)::text as root_task_id
               from public.integration_activity a
               left join public.integrations i on i.id = a.integration_id
               left join public.agents ag on ag.id = a.agent_id
               left join public.users u on u.id = a.user_id
               left join public.tasks t on t.id = a.task_id
               where a.organization_id = $1::uuid order by a.created_at desc limit $2""",
            org.id,
            limit,
        )
    return [dict(r) for r in rows]


@router.post("/organizations/{slug}/integrations/{provider}", status_code=201)
async def connect(
    slug: str, provider: str, body: ConnectIn, user: CurrentUserDep, request: Request
) -> dict[str, Any]:
    p = _provider(provider)
    if p.auth != "token":
        raise HTTPException(status_code=400, detail=f"{p.name} connects with sign-in, not a token.")
    if not crypto.available():
        raise HTTPException(
            status_code=409, detail="Set ENCRYPTION_KEY on the server before connecting integrations."
        )
    label = (body.label or "").strip() or (p.name if not p.multiple else "")
    if not label:
        raise HTTPException(status_code=422, detail="Give this connection a name.")
    try:
        secrets, config = split_fields(p, body.values)
    except IntegrationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        await _check_limit(conn, org.id, p.slug, label)
    try:
        account = await service.verify(p, secrets, config)
    except IntegrationError as exc:
        async with get_pool().acquire() as conn:
            await service.record_activity(
                conn,
                organization_id=org.id,
                integration_id=None,
                provider=p.slug,
                action="connect",
                access="admin",
                status="failed",
                detail=str(exc),
                user_id=user.id,
            )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    async with user_transaction(user.claims) as conn:
        async with system_role(conn):
            integration_id = await service.save_connection(
                conn,
                organization_id=org.id,
                provider=p,
                label=label,
                account=account,
                config=config,
                creds=secrets,
                user_id=user.id,
            )
            await service.record_activity(
                conn,
                organization_id=org.id,
                integration_id=integration_id,
                provider=p.slug,
                action="connected",
                access="admin",
                status="success",
                detail=account,
                user_id=user.id,
            )
        await audit.record(
            conn,
            actor_id=user.id,
            action="integration.connected",
            organization_id=org.id,
            target_type="integration",
            target_id=integration_id,
            metadata={"provider": p.slug, "label": label},
            request=request,
        )
        row = await conn.fetchrow(CONNECTION_SELECT + " where i.id = $1::uuid", integration_id)
    return _connection(row)


@router.post("/organizations/{slug}/integrations/{provider}/oauth/start")
async def oauth_start(slug: str, provider: str, body: OAuthStartIn, user: CurrentUserDep) -> dict[str, str]:
    p = _provider(provider)
    if p.auth != "oauth":
        raise HTTPException(status_code=400, detail=f"{p.name} connects with a token.")
    if not crypto.available():
        raise HTTPException(
            status_code=409, detail="Set ENCRYPTION_KEY on the server before connecting integrations."
        )
    label = (body.label or "").strip() or p.name
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        await _check_limit(conn, org.id, p.slug, label)
        try:
            async with system_role(conn):
                url = await service.start_oauth(
                    conn, organization_id=org.id, provider=p, label=label, user_id=user.id
                )
        except IntegrationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"url": url}


@router.get("/integrations/oauth/callback", include_in_schema=False)
async def oauth_callback(state: str = "", code: str = "", error: str = "") -> RedirectResponse:
    web = get_settings().public_web_url.rstrip("/")
    if error or not code or not state:
        async with get_pool().acquire() as conn:
            slug = await conn.fetchval(
                """delete from public.oauth_states s using public.organizations o
                   where s.state = $1 and o.id = s.organization_id returning o.slug""",
                state,
            )
        target = f"{web}/o/{slug}/integrations" if slug else f"{web}/app"
        return RedirectResponse(f"{target}?error={quote(error or 'cancelled')}", status_code=303)
    try:
        slug, provider = await service.finish_oauth(get_pool(), state, code)
    except IntegrationError as exc:
        return RedirectResponse(f"{web}/app?integration_error={quote(str(exc))}", status_code=303)
    return RedirectResponse(f"{web}/o/{slug}/integrations?connected={provider}", status_code=303)


@router.post("/organizations/{slug}/integrations/connections/{integration_id}/test")
async def test_connection(slug: str, integration_id: str, user: CurrentUserDep) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        row = await conn.fetchrow(
            "select provider, label from public.integrations where id = $1::uuid and organization_id = $2::uuid",
            integration_id,
            org.id,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="Integration not found")
    p = _provider(row["provider"])
    try:
        _, creds = await service.load(get_pool(), org.id, p.slug, row["label"])
        config = creds.pop("_config")
        account = await service.verify(p, creds, config)
        status, detail, error = "success", account, None
    except IntegrationError as exc:
        status, detail, error = "failed", str(exc), str(exc)
    async with get_pool().acquire() as conn:
        await conn.execute(
            "update public.integrations set status = $2, last_error = $3, account = coalesce($4, account) where id = $1::uuid",
            integration_id,
            "connected" if error is None else "error",
            error,
            detail if error is None else None,
        )
        await service.record_activity(
            conn,
            organization_id=org.id,
            integration_id=integration_id,
            provider=p.slug,
            action="test",
            access="admin",
            status=status,
            detail=detail,
            user_id=user.id,
        )
    return {"ok": error is None, "detail": detail}


@router.delete("/organizations/{slug}/integrations/connections/{integration_id}", status_code=204)
async def disconnect(slug: str, integration_id: str, user: CurrentUserDep, request: Request) -> None:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        async with system_role(conn):
            row = await conn.fetchrow(
                "delete from public.integrations where id = $1::uuid and organization_id = $2::uuid returning provider, label",
                integration_id,
                org.id,
            )
            if row is None:
                raise HTTPException(status_code=404, detail="Integration not found")
            await service.record_activity(
                conn,
                organization_id=org.id,
                integration_id=None,
                provider=row["provider"],
                action="disconnected",
                access="admin",
                status="success",
                detail=row["label"],
                user_id=user.id,
            )
        await audit.record(
            conn,
            actor_id=user.id,
            action="integration.disconnected",
            organization_id=org.id,
            target_type="integration",
            target_id=integration_id,
            metadata={"provider": row["provider"]},
            request=request,
        )
