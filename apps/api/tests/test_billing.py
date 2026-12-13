"""Stripe billing: checkout, portal, signed idempotent webhooks that move the plan."""

import hashlib
import hmac
import json
import time

import httpx
import pytest

from app import billing
from app.config import get_settings
from app.db import get_pool
from tests.test_api import invite_and_join
from tests.test_engine import setup_org
from tests.test_knowledge import org_id

WH_SECRET = "whsec_test"


@pytest.fixture
def stripe(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(s, "stripe_webhook_secret", WH_SECRET)
    calls: list[httpx.Request] = []
    responses: dict[tuple[str, str], tuple[int, dict]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        status, body = responses.get(
            (request.method, request.url.path), (404, {"error": {"message": "nope"}})
        )
        return httpx.Response(status, json=body)

    monkeypatch.setattr(
        billing, "http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    return calls, responses


@pytest.fixture
async def priced_pro():
    async with get_pool().acquire() as conn:
        await conn.execute("update public.plans set stripe_price_id = 'price_pro123' where id = 'pro'")
    yield
    async with get_pool().acquire() as conn:
        await conn.execute("update public.plans set stripe_price_id = null where id = 'pro'")


def signed(event: dict, secret: str = WH_SECRET, ts: int | None = None) -> tuple[bytes, dict]:
    payload = json.dumps(event).encode()
    t = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return payload, {"stripe-signature": f"t={t},v1={sig}", "content-type": "application/json"}


def subscription(oid: str, status: str = "active", price: str = "price_pro123") -> dict:
    return {
        "id": "sub_1",
        "object": "subscription",
        "customer": "cus_1",
        "status": status,
        "metadata": {"organization_id": oid},
        "items": {"data": [{"price": {"id": price}, "current_period_end": int(time.time()) + 30 * 86400}]},
    }


async def plan_of(oid: str):
    async with get_pool().acquire() as conn:
        return await conn.fetchrow(
            "select plan_id, status::text, provider, customer_reference from public.subscriptions where organization_id = $1::uuid",
            oid,
        )


async def test_disabled_without_keys(client, make_user):
    owner, slug = await setup_org(client, make_user)
    info = (await client.get(f"/organizations/{slug}/billing", headers=owner.headers)).json()
    assert info["enabled"] is False and info["plan_id"] == "free"
    resp = await client.post(
        f"/organizations/{slug}/billing/checkout", json={"plan_id": "pro"}, headers=owner.headers
    )
    assert resp.status_code == 422  # pro has no Stripe price yet
    assert (await client.post("/billing/webhook", content=b"{}")).status_code == 409


async def test_checkout_webhook_flow(client, make_user, stripe, priced_pro):
    calls, responses = stripe
    owner, slug = await setup_org(client, make_user)
    oid = await org_id(slug)
    manager = await make_user()
    await invite_and_join(client, owner, slug, manager, role="manager")
    base = f"/organizations/{slug}/billing"

    info = (await client.get(base, headers=owner.headers)).json()
    assert info["enabled"] and info["purchasable"] == ["pro"] and info["can_manage"]
    assert (
        await client.post(f"{base}/checkout", json={"plan_id": "pro"}, headers=manager.headers)
    ).status_code == 403

    responses[("POST", "/v1/checkout/sessions")] = (
        200,
        {"id": "cs_1", "url": "https://checkout.stripe.com/c/cs_1"},
    )
    resp = await client.post(f"{base}/checkout", json={"plan_id": "pro"}, headers=owner.headers)
    assert resp.json() == {"url": "https://checkout.stripe.com/c/cs_1"}
    form = dict(httpx.QueryParams(calls[-1].content.decode()))
    assert form["line_items[0][price]"] == "price_pro123" and form["client_reference_id"] == oid
    assert form["mode"] == "subscription" and calls[-1].headers["authorization"] == "Bearer sk_test_123"

    # Bad signatures are rejected and change nothing.
    payload, headers = signed(
        {"id": "evt_x", "type": "customer.subscription.updated", "data": {"object": subscription(oid)}},
        secret="whsec_wrong",
    )
    assert (await client.post("/billing/webhook", content=payload, headers=headers)).status_code == 400
    old, old_headers = signed(
        {"id": "evt_y", "type": "x", "data": {"object": {}}}, ts=int(time.time()) - 3600
    )
    assert (await client.post("/billing/webhook", content=old, headers=old_headers)).status_code == 400
    assert (await plan_of(oid))["plan_id"] == "free"

    # checkout.session.completed: the subscription is fetched from Stripe and applied.
    responses[("GET", "/v1/subscriptions/sub_1")] = (200, subscription(oid))
    event = {
        "id": "evt_1",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "mode": "subscription",
                "subscription": "sub_1",
                "client_reference_id": oid,
                "customer": "cus_1",
            }
        },
    }
    payload, headers = signed(event)
    assert (await client.post("/billing/webhook", content=payload, headers=headers)).status_code == 200
    row = await plan_of(oid)
    assert (row["plan_id"], row["status"], row["provider"], row["customer_reference"]) == (
        "pro",
        "active",
        "stripe",
        "cus_1",
    )
    # The pro workflow limit now applies.
    info = (await client.get(base, headers=owner.headers)).json()
    assert info["managed_by_stripe"] and info["current_period_end"]
    # A second checkout is refused; the portal is the way to change plans.
    assert (
        await client.post(f"{base}/checkout", json={"plan_id": "pro"}, headers=owner.headers)
    ).status_code == 409
    responses[("POST", "/v1/billing_portal/sessions")] = (200, {"url": "https://billing.stripe.com/p/1"})
    assert (
        (await client.post(f"{base}/portal", headers=owner.headers))
        .json()["url"]
        .startswith("https://billing.stripe.com")
    )

    # Replaying the same event is a no-op.
    n = len(calls)
    assert (await client.post("/billing/webhook", content=payload, headers=headers)).status_code == 200
    assert len(calls) == n

    # Payment trouble, then cancellation back to free (customer kept).
    payload, headers = signed(
        {
            "id": "evt_2",
            "type": "customer.subscription.updated",
            "data": {"object": subscription(oid, status="past_due")},
        }
    )
    await client.post("/billing/webhook", content=payload, headers=headers)
    assert (await plan_of(oid))["status"] == "past_due"
    payload, headers = signed(
        {
            "id": "evt_3",
            "type": "customer.subscription.deleted",
            "data": {"object": subscription(oid, status="canceled")},
        }
    )
    await client.post("/billing/webhook", content=payload, headers=headers)
    row = await plan_of(oid)
    assert (row["plan_id"], row["status"], row["provider"], row["customer_reference"]) == (
        "free",
        "active",
        None,
        "cus_1",
    )
