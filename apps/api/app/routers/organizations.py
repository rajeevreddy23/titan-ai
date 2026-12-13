import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, Response, status

from app import audit
from app.auth import CurrentUserDep
from app.config import get_settings
from app.db import user_transaction
from app.rbac import OrgRole, at_least, can_manage_role, load_org
from app.routers.plans import PLAN_COLUMNS, plan_from_row
from app.schemas import (
    AcceptedInvitation,
    AuditEntry,
    Invitation,
    InvitationAccept,
    InvitationCreate,
    InvitationCreated,
    Member,
    MemberUpdate,
    OrgCreate,
    OrgOverview,
    OrgSummary,
    OrgUpdate,
    Subscription,
)

router = APIRouter(tags=["organizations"])


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- Organizations -----------------------------------------------------------


@router.post("/organizations", response_model=OrgSummary, status_code=201)
async def create_organization(body: OrgCreate, user: CurrentUserDep, request: Request) -> OrgSummary:
    async with user_transaction(user.claims) as conn:
        row = await conn.fetchrow(
            "select id::text, name, slug, created_at from public.create_organization($1, $2)",
            body.name,
            body.slug,
        )
        assert row is not None
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=row["id"],
            action="organization.created",
            target_type="organization",
            target_id=row["id"],
            metadata={"name": row["name"], "slug": row["slug"]},
            request=request,
        )
    return OrgSummary(**dict(row), role=OrgRole.OWNER)


@router.get("/organizations/{slug}", response_model=OrgOverview)
async def get_organization(slug: str, user: CurrentUserDep) -> OrgOverview:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org_row = await conn.fetchrow(
            "select created_at from public.organizations where id = $1::uuid", org.id
        )
        sub = await conn.fetchrow(
            f"""
            select s.status::text, s.current_period_start, s.current_period_end,
                   {", ".join("p." + c for c in PLAN_COLUMNS.split(", "))}
            from public.subscriptions s join public.plans p on p.id = s.plan_id
            where s.organization_id = $1::uuid
            """,
            org.id,
        )
        role_rows = await conn.fetch(
            """
            select role::text, count(*)::int as n from public.organization_members
            where organization_id = $1::uuid group by role
            """,
            org.id,
        )
        pending: int | None = None
        if at_least(org.role, OrgRole.ADMIN):
            pending = await conn.fetchval(
                """
                select count(*)::int from public.invitations
                where organization_id = $1::uuid and accepted_at is null
                  and revoked_at is null and expires_at > now()
                """,
                org.id,
            )
    if sub is None or org_row is None:
        raise HTTPException(status_code=500, detail="Organization has no subscription")
    plan = plan_from_row({k: sub[k] for k in PLAN_COLUMNS.split(", ")})
    role_counts = {r["role"]: r["n"] for r in role_rows}
    return OrgOverview(
        organization=OrgSummary(
            id=org.id, name=org.name, slug=org.slug, role=org.role, created_at=org_row["created_at"]
        ),
        subscription=Subscription(
            plan=plan,
            status=sub["status"],
            current_period_start=sub["current_period_start"],
            current_period_end=sub["current_period_end"],
        ),
        member_count=sum(role_counts.values()),
        pending_invitations=pending,
        role_counts=role_counts,
    )


@router.patch("/organizations/{slug}", response_model=OrgSummary)
async def update_organization(
    slug: str, body: OrgUpdate, user: CurrentUserDep, request: Request
) -> OrgSummary:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        row = await conn.fetchrow(
            """
            update public.organizations set name = $2 where id = $1::uuid
            returning id::text, name, slug, created_at
            """,
            org.id,
            body.name.strip(),
        )
        if row is None:
            raise HTTPException(status_code=403, detail="Not allowed")
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="organization.renamed",
            target_type="organization",
            target_id=org.id,
            metadata={"from": org.name, "to": row["name"]},
            request=request,
        )
    return OrgSummary(**dict(row), role=org.role)


@router.delete("/organizations/{slug}", status_code=204)
async def delete_organization(slug: str, user: CurrentUserDep) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.OWNER)
        result = await conn.execute("delete from public.organizations where id = $1::uuid", org.id)
        if result != "DELETE 1":
            raise HTTPException(status_code=403, detail="Not allowed")
    return Response(status_code=204)


# --- Members -----------------------------------------------------------------


@router.get("/organizations/{slug}/members", response_model=list[Member])
async def list_members(slug: str, user: CurrentUserDep) -> list[Member]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        rows = await conn.fetch(
            """
            select m.user_id::text, u.email, u.full_name, u.avatar_url,
                   m.role::text as role, m.created_at as joined_at
            from public.organization_members m
            join public.users u on u.id = m.user_id
            where m.organization_id = $1::uuid
            order by public.org_role_rank(m.role) desc, u.email
            """,
            org.id,
        )
    return [Member(**dict(r)) for r in rows]


@router.patch("/organizations/{slug}/members/{user_id}", response_model=Member)
async def update_member(
    slug: str, user_id: str, body: MemberUpdate, user: CurrentUserDep, request: Request
) -> Member:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        current = await conn.fetchval(
            """
            select role::text from public.organization_members
            where organization_id = $1::uuid and user_id = $2::uuid
            """,
            org.id,
            user_id,
        )
        if current is None:
            raise HTTPException(status_code=404, detail="Member not found")
        if not (can_manage_role(org.role, OrgRole(current)) and can_manage_role(org.role, body.role)):
            raise HTTPException(status_code=403, detail="You cannot assign or change this role")
        await conn.execute(
            """
            update public.organization_members set role = $3
            where organization_id = $1::uuid and user_id = $2::uuid
            """,
            org.id,
            user_id,
            body.role.value,
        )
        row = await conn.fetchrow(
            """
            select m.user_id::text, u.email, u.full_name, u.avatar_url,
                   m.role::text as role, m.created_at as joined_at
            from public.organization_members m join public.users u on u.id = m.user_id
            where m.organization_id = $1::uuid and m.user_id = $2::uuid
            """,
            org.id,
            user_id,
        )
        assert row is not None
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="member.role_changed",
            target_type="user",
            target_id=user_id,
            metadata={"from": current, "to": body.role.value, "email": row["email"]},
            request=request,
        )
    return Member(**dict(row))


@router.delete("/organizations/{slug}/members/{user_id}", status_code=204)
async def remove_member(slug: str, user_id: str, user: CurrentUserDep, request: Request) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        current = await conn.fetchval(
            """
            select role::text from public.organization_members
            where organization_id = $1::uuid and user_id = $2::uuid
            """,
            org.id,
            user_id,
        )
        if current is None:
            raise HTTPException(status_code=404, detail="Member not found")
        leaving = user_id == user.id
        if not leaving and not can_manage_role(org.role, OrgRole(current)):
            raise HTTPException(status_code=403, detail="You cannot remove this member")
        await conn.execute(
            "delete from public.organization_members where organization_id = $1::uuid and user_id = $2::uuid",
            org.id,
            user_id,
        )
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="member.left" if leaving else "member.removed",
            target_type="user",
            target_id=user_id,
            metadata={"role": current},
            request=request,
        )
    return Response(status_code=204)


# --- Invitations -------------------------------------------------------------

_INVITE_SELECT = """
    select i.id::text, i.email, i.role::text as role, u.email as invited_by_email,
           i.expires_at, i.created_at
    from public.invitations i left join public.users u on u.id = i.invited_by
"""


@router.get("/organizations/{slug}/invitations", response_model=list[Invitation])
async def list_invitations(slug: str, user: CurrentUserDep) -> list[Invitation]:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        rows = await conn.fetch(
            _INVITE_SELECT
            + """
            where i.organization_id = $1::uuid and i.accepted_at is null
              and i.revoked_at is null and i.expires_at > now()
            order by i.created_at desc
            """,
            org.id,
        )
    return [Invitation(**dict(r)) for r in rows]


@router.post("/organizations/{slug}/invitations", response_model=InvitationCreated, status_code=201)
async def create_invitation(
    slug: str, body: InvitationCreate, user: CurrentUserDep, request: Request
) -> InvitationCreated:
    settings = get_settings()
    if body.role == OrgRole.OWNER:
        raise HTTPException(status_code=422, detail="Invite as admin, then transfer ownership")
    token = secrets.token_urlsafe(32)
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        if not can_manage_role(org.role, body.role):
            raise HTTPException(status_code=403, detail="You cannot invite with this role")
        already = await conn.fetchval(
            """
            select 1 from public.organization_members m join public.users u on u.id = m.user_id
            where m.organization_id = $1::uuid and lower(u.email) = lower($2)
            """,
            org.id,
            body.email,
        )
        if already:
            raise HTTPException(status_code=409, detail="That person is already a member")
        # Expire any stale pending invite for the same address so a new one can be issued.
        await conn.execute(
            """
            update public.invitations set revoked_at = now()
            where organization_id = $1::uuid and lower(email) = lower($2)
              and accepted_at is null and revoked_at is null and expires_at <= now()
            """,
            org.id,
            body.email,
        )
        invite_id = await conn.fetchval(
            """
            insert into public.invitations (organization_id, email, role, token_hash, invited_by, expires_at)
            values ($1::uuid, $2, $3, $4, $5::uuid, $6)
            returning id::text
            """,
            org.id,
            str(body.email).lower(),
            body.role.value,
            _hash_token(token),
            user.id,
            datetime.now(UTC) + timedelta(days=settings.invitation_ttl_days),
        )
        row = await conn.fetchrow(_INVITE_SELECT + " where i.id = $1::uuid", invite_id)
        assert row is not None
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="invitation.created",
            target_type="invitation",
            target_id=invite_id,
            metadata={"email": row["email"], "role": row["role"]},
            request=request,
        )
    accept_url = f"{settings.public_web_url.rstrip('/')}/invite/{token}"
    return InvitationCreated(**dict(row), accept_url=accept_url)


@router.delete("/organizations/{slug}/invitations/{invitation_id}", status_code=204)
async def revoke_invitation(
    slug: str, invitation_id: str, user: CurrentUserDep, request: Request
) -> Response:
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        result = await conn.execute(
            """
            update public.invitations set revoked_at = now()
            where id = $1::uuid and organization_id = $2::uuid
              and accepted_at is null and revoked_at is null
            """,
            invitation_id,
            org.id,
        )
        if result != "UPDATE 1":
            raise HTTPException(status_code=404, detail="Invitation not found")
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org.id,
            action="invitation.revoked",
            target_type="invitation",
            target_id=invitation_id,
            request=request,
        )
    return Response(status_code=204)


@router.post("/invitations/accept", response_model=AcceptedInvitation)
async def accept_invitation(
    body: InvitationAccept, user: CurrentUserDep, request: Request
) -> AcceptedInvitation:
    async with user_transaction(user.claims) as conn:
        org_id = await conn.fetchval("select public.accept_invitation($1)::text", body.token)
        slug = await conn.fetchval("select slug from public.organizations where id = $1::uuid", org_id)
        await audit.record(
            conn,
            actor_id=user.id,
            organization_id=org_id,
            action="invitation.accepted",
            target_type="user",
            target_id=user.id,
            request=request,
        )
    if slug is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    return AcceptedInvitation(organization_slug=slug)


# --- Audit log ---------------------------------------------------------------


@router.get("/organizations/{slug}/audit-logs", response_model=list[AuditEntry])
async def list_audit_logs(slug: str, user: CurrentUserDep, limit: int = 50) -> list[AuditEntry]:
    limit = max(1, min(limit, 200))
    async with user_transaction(user.claims) as conn:
        org = await load_org(conn, slug)
        org.require(OrgRole.ADMIN)
        rows = await conn.fetch(
            """
            select a.id, a.action, u.email as actor_email, a.target_type, a.target_id,
                   a.metadata, a.created_at
            from public.audit_logs a left join public.users u on u.id = a.actor_id
            where a.organization_id = $1::uuid
            order by a.created_at desc, a.id desc
            limit $2
            """,
            org.id,
            limit,
        )
    return [
        AuditEntry(
            **{
                **dict(r),
                "metadata": json.loads(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"],
            }
        )
        for r in rows
    ]
