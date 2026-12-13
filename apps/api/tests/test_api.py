import asyncpg
from httpx import AsyncClient

from tests.conftest import unique_slug


async def create_org(client: AsyncClient, user, name: str = "Acme Labs") -> str:
    slug = unique_slug()
    resp = await client.post("/organizations", json={"name": name, "slug": slug}, headers=user.headers)
    assert resp.status_code == 201, resp.text
    assert resp.json()["role"] == "owner"
    return slug


async def invite_and_join(client: AsyncClient, owner, slug: str, member, role: str = "employee") -> None:
    resp = await client.post(
        f"/organizations/{slug}/invitations",
        json={"email": member.email, "role": role},
        headers=owner.headers,
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["accept_url"].rsplit("/", 1)[1]
    resp = await client.post("/invitations/accept", json={"token": token}, headers=member.headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["organization_slug"] == slug


async def test_health(client):
    resp = await client.get("/health")
    assert resp.json() == {"status": "ok", "database": "ok"}


async def test_requires_auth(client):
    assert (await client.get("/me")).status_code == 401
    bad = {"Authorization": "Bearer not-a-jwt"}
    assert (await client.get("/me", headers=bad)).status_code == 401


async def test_profile_created_from_auth_user(client, make_user):
    user = await make_user()
    resp = await client.get("/me", headers=user.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["email"] == user.email
    assert body["full_name"] == "Test User"
    assert body["is_super_admin"] is False

    resp = await client.patch("/me", json={"full_name": "Ada"}, headers=user.headers)
    assert resp.json()["full_name"] == "Ada"


async def test_plans_are_configurable_data(client):
    resp = await client.get("/plans")
    ids = [p["id"] for p in resp.json()]
    assert ids == ["free", "pro", "business", "enterprise"]
    assert resp.json()[0]["limits"]["ai_employees"] == 3


async def test_create_org_and_overview(client, make_user):
    owner = await make_user()
    slug = await create_org(client, owner)

    resp = await client.get(f"/organizations/{slug}", headers=owner.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["member_count"] == 1
    assert body["role_counts"] == {"owner": 1}
    assert body["subscription"]["plan"]["id"] == "free"
    assert body["pending_invitations"] == 0

    orgs = (await client.get("/me/organizations", headers=owner.headers)).json()
    assert [o["slug"] for o in orgs] == [slug]

    logs = (await client.get(f"/organizations/{slug}/audit-logs", headers=owner.headers)).json()
    assert logs[0]["action"] == "organization.created"


async def test_duplicate_slug_conflicts(client, make_user):
    owner = await make_user()
    slug = await create_org(client, owner)
    resp = await client.post("/organizations", json={"name": "Other", "slug": slug}, headers=owner.headers)
    assert resp.status_code == 409


async def test_invalid_slug_rejected(client, make_user):
    owner = await make_user()
    resp = await client.post(
        "/organizations", json={"name": "Bad", "slug": "Bad Slug!"}, headers=owner.headers
    )
    assert resp.status_code == 422


async def test_org_isolation(client, make_user):
    alice, bob = await make_user(), await make_user()
    alice_org = await create_org(client, alice)
    await create_org(client, bob)

    for path in ("", "/members", "/invitations", "/audit-logs"):
        resp = await client.get(f"/organizations/{alice_org}{path}", headers=bob.headers)
        assert resp.status_code == 404, path
    assert (
        await client.patch(f"/organizations/{alice_org}", json={"name": "Hacked"}, headers=bob.headers)
    ).status_code == 404


async def test_rls_blocks_direct_access(database, make_user, client):
    """Even raw SQL as another user cannot see or change a foreign org."""
    alice, bob = await make_user(), await make_user()
    slug = await create_org(client, alice)
    conn = await asyncpg.connect(database)
    try:
        async with conn.transaction():
            await conn.execute("select set_config('request.jwt.claims', $1, true)", f'{{"sub": "{bob.id}"}}')
            await conn.execute("set local role authenticated")
            assert await conn.fetchval("select count(*) from organizations where slug = $1", slug) == 0
            assert (
                await conn.fetchval(
                    "select count(*) from subscriptions s join organizations o "
                    "on o.id = s.organization_id where o.slug = $1",
                    slug,
                )
                == 0
            )
            result = await conn.execute("update organizations set name = 'x' where slug = $1", slug)
            assert result == "UPDATE 0"
            try:
                await conn.execute(
                    "insert into organization_members (organization_id, user_id, role) "
                    "select id, $1::uuid, 'owner' from organizations limit 1",
                    bob.id,
                )
                raise AssertionError("insert should be denied")
            except asyncpg.InsufficientPrivilegeError:
                pass
    finally:
        await conn.close()


async def test_cannot_self_promote_to_super_admin(database, make_user):
    user = await make_user()
    conn = await asyncpg.connect(database)
    try:
        async with conn.transaction():
            await conn.execute("select set_config('request.jwt.claims', $1, true)", f'{{"sub": "{user.id}"}}')
            await conn.execute("set local role authenticated")
            try:
                await conn.execute("update users set is_super_admin = true where id = $1::uuid", user.id)
                raise AssertionError("should be denied")
            except asyncpg.InsufficientPrivilegeError:
                pass
    finally:
        await conn.close()


async def test_invitation_flow(client, make_user):
    owner, member = await make_user(), await make_user()
    slug = await create_org(client, owner)
    await invite_and_join(client, owner, slug, member, role="manager")

    members = (await client.get(f"/organizations/{slug}/members", headers=member.headers)).json()
    assert {m["email"]: m["role"] for m in members} == {owner.email: "owner", member.email: "manager"}
    # Managers cannot see invitations or audit logs.
    assert (await client.get(f"/organizations/{slug}/invitations", headers=member.headers)).status_code == 403
    assert (await client.get(f"/organizations/{slug}/audit-logs", headers=member.headers)).status_code == 403


async def test_invitation_bound_to_email(client, make_user):
    owner, intended, stranger = await make_user(), await make_user(), await make_user()
    slug = await create_org(client, owner)
    resp = await client.post(
        f"/organizations/{slug}/invitations", json={"email": intended.email}, headers=owner.headers
    )
    token = resp.json()["accept_url"].rsplit("/", 1)[1]
    resp = await client.post("/invitations/accept", json={"token": token}, headers=stranger.headers)
    assert resp.status_code == 403
    resp = await client.post("/invitations/accept", json={"token": "x" * 43}, headers=intended.headers)
    assert resp.status_code == 404


async def test_revoked_invitation_cannot_be_used(client, make_user):
    owner, member = await make_user(), await make_user()
    slug = await create_org(client, owner)
    resp = await client.post(
        f"/organizations/{slug}/invitations", json={"email": member.email}, headers=owner.headers
    )
    invite = resp.json()
    token = invite["accept_url"].rsplit("/", 1)[1]
    assert (
        await client.delete(f"/organizations/{slug}/invitations/{invite['id']}", headers=owner.headers)
    ).status_code == 204
    resp = await client.post("/invitations/accept", json={"token": token}, headers=member.headers)
    assert resp.status_code == 404


async def test_role_boundaries(client, make_user):
    owner, admin, employee = await make_user(), await make_user(), await make_user()
    slug = await create_org(client, owner)
    await invite_and_join(client, owner, slug, admin, role="admin")
    await invite_and_join(client, owner, slug, employee, role="employee")

    # Employees cannot manage members.
    resp = await client.patch(
        f"/organizations/{slug}/members/{admin.id}", json={"role": "viewer"}, headers=employee.headers
    )
    assert resp.status_code == 403
    # Admins cannot demote owners or promote anyone to admin.
    resp = await client.patch(
        f"/organizations/{slug}/members/{owner.id}", json={"role": "viewer"}, headers=admin.headers
    )
    assert resp.status_code == 403
    resp = await client.patch(
        f"/organizations/{slug}/members/{employee.id}", json={"role": "admin"}, headers=admin.headers
    )
    assert resp.status_code == 403
    # Admins cannot invite admins.
    resp = await client.post(
        f"/organizations/{slug}/invitations",
        json={"email": "new@example.com", "role": "admin"},
        headers=admin.headers,
    )
    assert resp.status_code == 403
    # Admins can manage lower roles.
    resp = await client.patch(
        f"/organizations/{slug}/members/{employee.id}", json={"role": "manager"}, headers=admin.headers
    )
    assert resp.status_code == 200 and resp.json()["role"] == "manager"
    # Only owners can delete the organization.
    assert (await client.delete(f"/organizations/{slug}", headers=admin.headers)).status_code == 403


async def test_last_owner_is_protected(client, make_user):
    owner = await make_user()
    slug = await create_org(client, owner)
    resp = await client.patch(
        f"/organizations/{slug}/members/{owner.id}", json={"role": "admin"}, headers=owner.headers
    )
    assert resp.status_code == 409
    resp = await client.delete(f"/organizations/{slug}/members/{owner.id}", headers=owner.headers)
    assert resp.status_code == 409


async def test_member_can_leave_and_owner_can_delete(client, make_user):
    owner, member = await make_user(), await make_user()
    slug = await create_org(client, owner)
    await invite_and_join(client, owner, slug, member)
    assert (
        await client.delete(f"/organizations/{slug}/members/{member.id}", headers=member.headers)
    ).status_code == 204
    assert (await client.get(f"/organizations/{slug}", headers=member.headers)).status_code == 404
    assert (await client.delete(f"/organizations/{slug}", headers=owner.headers)).status_code == 204
    assert (await client.get(f"/organizations/{slug}", headers=owner.headers)).status_code == 404
