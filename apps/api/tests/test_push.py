"""Web push: subscriptions are per-user under RLS, delivery is queued only when configured,
and endpoints the push service reports as gone are removed."""

import pytest

from app import push
from app.config import get_settings
from app.db import get_pool
from app.engine.common import notify
from app.worker import drain
from tests.test_engine import setup_org
from tests.test_knowledge import org_id

SUB = {"endpoint": "https://push.example.com/send/abc123", "keys": {"p256dh": "B" * 40, "auth": "a" * 16}}


@pytest.fixture
def vapid(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "vapid_public_key", "BPublicKeyForTests")
    monkeypatch.setattr(s, "vapid_private_key", "private-key-for-tests")


async def test_push_disabled_without_keys(client, make_user):
    user = await make_user()
    cfg = (await client.get("/push/config", headers=user.headers)).json()
    assert cfg == {"enabled": False, "public_key": None, "devices": 0}
    resp = await client.post("/push/subscriptions", json=SUB, headers=user.headers)
    assert resp.status_code == 409
    async with get_pool().acquire() as conn:
        await notify(conn, organization_id=await _any_org(client, make_user), kind="t", title="x")
        assert await conn.fetchval("select count(*) from public.jobs where kind = 'send_push'") == 0


async def _any_org(client, make_user):
    _, slug = await setup_org(client, make_user)
    return await org_id(slug)


async def test_subscribe_and_deliver(client, make_user, vapid, monkeypatch):
    owner, slug = await setup_org(client, make_user)
    other = await make_user()
    oid = await org_id(slug)
    sub = {**SUB, "endpoint": "https://push.example.com/send/owner-1"}
    assert (await client.post("/push/subscriptions", json=sub, headers=owner.headers)).status_code == 201
    other_sub = {**SUB, "endpoint": "https://push.example.com/send/other-1"}
    assert (
        await client.post("/push/subscriptions", json=other_sub, headers=other.headers)
    ).status_code == 201
    assert (await client.get("/push/config", headers=owner.headers)).json()["devices"] == 1
    # Non-https endpoints are rejected.
    bad = {**SUB, "endpoint": "http://insecure.example.com/x"}
    assert (await client.post("/push/subscriptions", json=bad, headers=owner.headers)).status_code == 422

    sent: list[tuple[str, str]] = []

    def fake_send(s, payload):
        sent.append((s["endpoint"], payload))
        return 201

    monkeypatch.setattr(push, "_send", fake_send)
    async with get_pool().acquire() as conn:
        await notify(
            conn, organization_id=oid, kind="approval", title="Approval needed", body="Send email?", link="/x"
        )
    await drain(get_pool())
    # Only members of the organization receive it; the other user is not a member.
    assert [e for e, _ in sent] == ["https://push.example.com/send/owner-1"]
    assert '"Approval needed"' in sent[0][1]
    assert f'"/o/{slug}/x"' in sent[0][1]


async def test_gone_subscription_removed_and_unsubscribe(client, make_user, vapid, monkeypatch):
    user = await make_user()
    sub = {**SUB, "endpoint": "https://push.example.com/send/gone-1"}
    await client.post("/push/subscriptions", json=sub, headers=user.headers)
    monkeypatch.setattr(push, "_send", lambda s, p: 410)
    result = (await client.post("/push/test", headers=user.headers)).json()
    assert result == {"sent": 0, "gone": 1, "failed": 0}
    assert (await client.get("/push/config", headers=user.headers)).json()["devices"] == 0

    sub2 = {**SUB, "endpoint": "https://push.example.com/send/gone-2"}
    await client.post("/push/subscriptions", json=sub2, headers=user.headers)
    # Another user cannot remove someone else's device.
    stranger = await make_user()
    await client.post("/push/unsubscribe", json={"endpoint": sub2["endpoint"]}, headers=stranger.headers)
    assert (await client.get("/push/config", headers=user.headers)).json()["devices"] == 1
    await client.post("/push/unsubscribe", json={"endpoint": sub2["endpoint"]}, headers=user.headers)
    assert (await client.get("/push/config", headers=user.headers)).json()["devices"] == 0
