from fastapi import APIRouter, HTTPException

from app.auth import CurrentUserDep
from app.db import user_transaction
from app.schemas import OrgSummary, Profile, ProfileUpdate

router = APIRouter(prefix="/me", tags=["me"])

_PROFILE_SQL = "select id::text, email, full_name, avatar_url, is_super_admin from public.users where id = $1"


@router.get("", response_model=Profile)
async def get_me(user: CurrentUserDep) -> Profile:
    async with user_transaction(user.claims) as conn:
        row = await conn.fetchrow(_PROFILE_SQL, user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    return Profile(**dict(row))


@router.patch("", response_model=Profile)
async def update_me(body: ProfileUpdate, user: CurrentUserDep) -> Profile:
    async with user_transaction(user.claims) as conn:
        await conn.execute(
            "update public.users set full_name = $2, avatar_url = $3 where id = $1",
            user.id,
            body.full_name,
            body.avatar_url,
        )
        row = await conn.fetchrow(_PROFILE_SQL, user.id)
    assert row is not None
    return Profile(**dict(row))


@router.get("/organizations", response_model=list[OrgSummary])
async def my_organizations(user: CurrentUserDep) -> list[OrgSummary]:
    async with user_transaction(user.claims) as conn:
        rows = await conn.fetch(
            """
            select o.id::text, o.name, o.slug, m.role::text as role, o.created_at
            from public.organizations o
            join public.organization_members m on m.organization_id = o.id
            where m.user_id = $1
            order by o.created_at
            """,
            user.id,
        )
    return [OrgSummary(**dict(r)) for r in rows]
