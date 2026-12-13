"""Billing: Stripe Checkout for plan upgrades, the customer portal, and webhooks."""

import json
import logging
from datetime import UTC, datetime
from typing import Any

import asyncpg
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app import audit, billing
from app.auth import CurrentUserDep
from app.config import get_settings
from app.db import get_pool, system_role, user_transaction
from app.rbac import OrgRole, load_org

router = APIRouter(tags=["billing"])
log = logging.getLogger("titan.billing")


class CheckoutIn(BaseModel):
    plan_id: str


@router.get("/organizations/{slug}/billing")
async def billing_overview(slug: str, user: CurrentUserDep) -> dict[str, Any]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        async with system_role(conn):
            sub = await conn.fetchrow(
                """select plan_id, status::text as status, current_period_end, provider, customer_reference
                   from public.subscriptions where organization_id = $1::uuid""",
                org.id,
            )
            purchasable = await conn.fetch(
                "select id from public.plans where is_active and stripe_price_id is not null order by sort_order"
            )
    return {
        "enabled": billing.enabled(),
        "plan_id": sub["plan_id"] if sub else "free",
        "status": sub["status"] if sub else "active",
        "current_period_end": sub["current_period_end"] if sub else None,
        "managed_by_stripe": bool(sub and sub["provider"] == "stripe"),
        "has_customer": bool(sub and sub["customer_reference"]),
        "can_manage": org.role in (OrgRole.OWNER, OrgRole.ADMIN),
        "purchasable": [r["id"] for r in purchasable],
    }


@router.post("/organizations/{slug}/billing/checkout")
async def checkout(slug: str, body: CheckoutIn, user: CurrentUserDep, request: Request) -> dict[str, str]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        async with system_role(conn):
            plan = await conn.fetchrow(
                "select id, name, stripe_price_id from public.plans where id = $1 and is_active", body.plan_id
            )
            sub = await conn.fetchrow(
                "select provider, status::text as status, customer_reference from public.subscriptions where organization_id = $1::uuid",
                org.id,
            )
            email = await conn.fetchval("select email from public.users where id = $1", user.id)
    if plan is None or not plan["stripe_price_id"]:
        raise HTTPException(status_code=422, detail="That plan cannot be bought online. Contact sales.")
    if sub and sub["provider"] == "stripe" and sub["status"] in ("active", "trialing", "past_due"):
        raise HTTPException(
            status_code=409, detail="You already have a subscription. Change it in the billing portal."
        )
    web = get_settings().public_web_url.rstrip("/")
    data: dict[str, Any] = {
        "mode": "subscription",
        "line_items[0][price]": plan["stripe_price_id"],
        "line_items[0][quantity]": 1,
        "success_url": f"{web}/o/{org.slug}/billing?checkout=success",
        "cancel_url": f"{web}/o/{org.slug}/billing?checkout=cancelled",
        "client_reference_id": org.id,
        "metadata[organization_id]": org.id,
        "subscription_data[metadata][organization_id]": org.id,
        "allow_promotion_codes": "true",
    }
    if sub and sub["customer_reference"]:
        data["customer"] = sub["customer_reference"]
    elif email:
        data["customer_email"] = email
    try:
        session = await billing.call("POST", "/checkout/sessions", data)
    except billing.BillingError as exc:
        raise HTTPException(status_code=502 if billing.enabled() else 409, detail=str(exc)) from exc
    async with user_transaction(user.claims) as conn:
        await audit.record(
            conn,
            actor_id=user.id,
            action="billing.checkout_started",
            organization_id=org.id,
            target_type="plan",
            target_id=plan["id"],
            request=request,
        )
    return {"url": str(session["url"])}


@router.post("/organizations/{slug}/billing/portal")
async def portal(slug: str, user: CurrentUserDep) -> dict[str, str]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        async with system_role(conn):
            customer = await conn.fetchval(
                "select customer_reference from public.subscriptions where organization_id = $1::uuid", org.id
            )
    if not customer:
        raise HTTPException(status_code=409, detail="There is no payment account yet. Choose a plan first.")
    web = get_settings().public_web_url.rstrip("/")
    try:
        session = await billing.call(
            "POST",
            "/billing_portal/sessions",
            {"customer": customer, "return_url": f"{web}/o/{org.slug}/billing"},
        )
    except billing.BillingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"url": str(session["url"])}


async def _apply_subscription(
    conn: asyncpg.Connection, sub: dict[str, Any], org_hint: str | None
) -> str | None:
    """Mirror a Stripe subscription onto the organization's plan."""
    org_id = (sub.get("metadata") or {}).get("organization_id") or org_hint
    customer = sub.get("customer")
    if not org_id and customer:
        org_id = await conn.fetchval(
            "select organization_id::text from public.subscriptions where customer_reference = $1", customer
        )
    if not org_id:
        log.warning("Stripe subscription %s has no organization", sub.get("id"))
        return None
    items = (sub.get("items") or {}).get("data") or []
    price_id = items[0]["price"]["id"] if items else None
    status = billing.STATUS.get(str(sub.get("status")), "incomplete")
    period_end = (items[0].get("current_period_end") if items else None) or sub.get("current_period_end")
    plan_id = await conn.fetchval("select id from public.plans where stripe_price_id = $1", price_id)
    if status == "canceled" or plan_id is None:
        # Ended (or an unknown price): back to the free plan, keeping the customer for resubscribing.
        if plan_id is None and status != "canceled":
            log.warning("Stripe price %s is not mapped to a plan", price_id)
        plan_id, status, provider, reference = "free", "active", None, None
    else:
        provider, reference = "stripe", sub.get("id")
    await conn.execute(
        """insert into public.subscriptions (organization_id, plan_id, status, current_period_start, current_period_end,
                                             provider, provider_reference, customer_reference)
           values ($1::uuid, $2, $3::public.subscription_status, now(), $4, $5, $6, $7)
           on conflict (organization_id) do update set plan_id = excluded.plan_id, status = excluded.status,
             current_period_end = excluded.current_period_end, provider = excluded.provider,
             provider_reference = excluded.provider_reference,
             customer_reference = coalesce(excluded.customer_reference, public.subscriptions.customer_reference),
             current_period_start = case when public.subscriptions.plan_id is distinct from excluded.plan_id
                                         then now() else public.subscriptions.current_period_start end,
             updated_at = now()""",
        org_id,
        plan_id,
        status,
        datetime.fromtimestamp(period_end, UTC) if period_end else None,
        provider,
        reference,
        customer,
    )
    return str(org_id)


@router.post("/billing/webhook", include_in_schema=False)
async def webhook(request: Request) -> dict[str, bool]:
    secret = get_settings().stripe_webhook_secret
    if not secret:
        raise HTTPException(status_code=409, detail="Stripe webhooks are not configured")
    payload = await request.body()
    try:
        billing.verify_signature(payload, request.headers.get("stripe-signature", ""), secret)
    except billing.BillingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    event = json.loads(payload)
    kind = str(event.get("type"))
    obj = event.get("data", {}).get("object", {})

    async with get_pool().acquire() as conn:
        if await conn.fetchval(
            "select exists(select 1 from public.billing_events where id = $1)", str(event.get("id"))
        ):
            return {"received": True}

    sub: dict[str, Any] | None = None
    org_hint: str | None = None
    if kind == "checkout.session.completed" and obj.get("mode") == "subscription" and obj.get("subscription"):
        org_hint = obj.get("client_reference_id")
        try:
            sub = await billing.call("GET", f"/subscriptions/{obj['subscription']}")
        except billing.BillingError as exc:
            # Let Stripe retry later.
            raise HTTPException(status_code=502, detail=str(exc)) from exc
    elif kind in (
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
    ):
        sub = obj

    async with get_pool().acquire() as conn, conn.transaction():
        first = await conn.fetchval(
            "insert into public.billing_events (id, type) values ($1, $2) on conflict (id) do nothing returning id",
            str(event.get("id")),
            kind,
        )
        if first is None:
            return {"received": True}
        if sub is not None:
            org_id = await _apply_subscription(conn, sub, org_hint)
            await conn.execute(
                "update public.billing_events set organization_id = $2::uuid where id = $1",
                str(event.get("id")),
                org_id,
            )
    return {"received": True}
