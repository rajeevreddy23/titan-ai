"""Organization roles and the permission matrix shared by every endpoint."""

from enum import StrEnum

from fastapi import HTTPException, status

from app.db import Connection


class OrgRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MANAGER = "manager"
    EMPLOYEE = "employee"
    VIEWER = "viewer"


ROLE_RANK: dict[OrgRole, int] = {
    OrgRole.OWNER: 50,
    OrgRole.ADMIN: 40,
    OrgRole.MANAGER: 30,
    OrgRole.EMPLOYEE: 20,
    OrgRole.VIEWER: 10,
}


def at_least(role: OrgRole | None, minimum: OrgRole) -> bool:
    return role is not None and ROLE_RANK[role] >= ROLE_RANK[minimum]


def can_manage_role(actor: OrgRole, target: OrgRole) -> bool:
    """Owners manage everyone; admins manage roles below admin."""
    if actor == OrgRole.OWNER:
        return True
    return actor == OrgRole.ADMIN and ROLE_RANK[target] < ROLE_RANK[OrgRole.ADMIN]


class OrgContext:
    def __init__(self, org_id: str, slug: str, name: str, role: OrgRole):
        self.id = org_id
        self.slug = slug
        self.name = name
        self.role = role

    def require(self, minimum: OrgRole) -> None:
        if not at_least(self.role, minimum):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires the {minimum.value} role or higher",
            )


async def load_org(conn: Connection, slug: str) -> OrgContext:
    """Resolve an organization the caller belongs to. RLS hides the rest."""
    row = await conn.fetchrow(
        """
        select o.id::text as id, o.slug, o.name, public.current_org_role(o.id)::text as role
        from public.organizations o
        where o.slug = $1
        """,
        slug,
    )
    if row is None or row["role"] is None:
        # Same answer whether it does not exist or the caller is not a member.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    return OrgContext(row["id"], row["slug"], row["name"], OrgRole(row["role"]))
