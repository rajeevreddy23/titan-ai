"""Super-admin platform administration."""

from tests.test_engine import setup_org
from tests.test_knowledge import org_id


async def test_admin_requires_super_admin(client, make_user):
    user = await make_user()
    assert (await client.get("/admin/overview", headers=user.headers)).status_code == 403
    resp = await client.put(
        "/admin/plans/pro", json={"name": "Pro", "limits": {"workflows": 1}}, headers=user.headers
    )
    assert resp.status_code == 403


async def test_edit_plan_and_move_org(client, make_user):
    admin = await make_user(super_admin=True)
    owner, slug = await setup_org(client, make_user)
    oid = await org_id(slug)
    data = (await client.get("/admin/overview", headers=admin.headers)).json()
    assert data["totals"]["organizations"] >= 1
    assert any(o["slug"] == slug and o["plan_id"] == "free" for o in data["organizations"])
    assert "integrations" in data["limit_keys"]

    bad = await client.put(
        "/admin/plans/free", json={"name": "Free", "limits": {"bogus": 1}}, headers=admin.headers
    )
    assert bad.status_code == 422
    resp = await client.put(
        "/admin/plans/free",
        json={
            "name": "Free",
            "description": "Try it",
            "price_monthly_cents": 0,
            "limits": {"workflows": 0},
            "features": ["Command Center"],
        },
        headers=admin.headers,
    )
    assert resp.status_code == 200
    # The new limit is enforced immediately for organizations on that plan.
    created = await client.post(f"/organizations/{slug}/workflows", json={"name": "W"}, headers=owner.headers)
    assert created.status_code == 402

    moved = await client.put(
        f"/admin/organizations/{oid}/plan", json={"plan_id": "pro"}, headers=admin.headers
    )
    assert moved.json() == {"ok": True}
    created = await client.post(f"/organizations/{slug}/workflows", json={"name": "W"}, headers=owner.headers)
    assert created.status_code == 201, created.text
    # Restore the free plan's workflow limit for other tests.
    await client.put(
        "/admin/plans/free", json={"name": "Free", "limits": {"workflows": 2}}, headers=admin.headers
    )
