"""Web push: public key discovery and per-device subscriptions for the current user."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import push
from app.auth import CurrentUserDep
from app.config import get_settings
from app.db import get_pool, system_role, user_transaction

router = APIRouter(prefix="/push", tags=["push"])


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=10, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class Subscription(BaseModel):
    endpoint: str = Field(max_length=1000, pattern=r"^https://")
    keys: PushKeys
    user_agent: str | None = Field(default=None, max_length=300)


class Unsubscribe(BaseModel):
    endpoint: str = Field(max_length=1000)


@router.get("/config")
async def config(user: CurrentUserDep) -> dict[str, object]:
    async with user_transaction(user.claims) as conn:
        devices = await conn.fetchval(
            "select count(*) from public.push_subscriptions where user_id = $1", user.id
        )
    return {
        "enabled": push.enabled(),
        "public_key": get_settings().vapid_public_key or None,
        "devices": devices,
    }


@router.post("/subscriptions", status_code=201)
async def subscribe(body: Subscription, user: CurrentUserDep) -> dict[str, bool]:
    if not push.enabled():
        raise HTTPException(status_code=409, detail="Push notifications are not configured on this server.")
    async with user_transaction(user.claims) as conn:
        # A browser endpoint belongs to whoever subscribed last on that device,
        # so a previous owner's row is replaced. Done as the system role because
        # the user cannot see (or delete) another user's row under RLS.
        async with system_role(conn):
            await conn.execute(
                """insert into public.push_subscriptions (user_id, endpoint, p256dh, auth, user_agent)
                   values ($1, $2, $3, $4, $5)
                   on conflict (endpoint) do update set user_id = excluded.user_id, p256dh = excluded.p256dh,
                     auth = excluded.auth, user_agent = excluded.user_agent, created_at = now()""",
                user.id,
                body.endpoint,
                body.keys.p256dh,
                body.keys.auth,
                body.user_agent,
            )
    return {"ok": True}


@router.post("/unsubscribe")
async def unsubscribe(body: Unsubscribe, user: CurrentUserDep) -> dict[str, bool]:
    async with user_transaction(user.claims) as conn:
        await conn.execute("delete from public.push_subscriptions where endpoint = $1", body.endpoint)
    return {"ok": True}


@router.post("/test")
async def test_push(user: CurrentUserDep) -> dict[str, int]:
    if not push.enabled():
        raise HTTPException(status_code=409, detail="Push notifications are not configured on this server.")

    return await push.send_push(
        get_pool(),
        {
            "organization_id": None,
            "user_id": user.id,
            "title": "TITAN test notification",
            "body": "Push is working on this device.",
            "link": "/app",
        },
    )
