from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field

from app.rbac import OrgRole

SLUG_PATTERN = r"^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$"


class Profile(BaseModel):
    id: str
    email: str
    full_name: str | None
    avatar_url: str | None
    is_super_admin: bool


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=500)


class Plan(BaseModel):
    id: str
    name: str
    description: str
    price_monthly_cents: int | None
    limits: dict[str, int]
    features: list[str]


class OrgSummary(BaseModel):
    id: str
    name: str
    slug: str
    role: OrgRole
    created_at: datetime


class OrgCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    slug: str = Field(pattern=SLUG_PATTERN)


class OrgUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=80)


class Subscription(BaseModel):
    plan: Plan
    status: str
    current_period_start: datetime
    current_period_end: datetime | None


class OrgOverview(BaseModel):
    organization: OrgSummary
    subscription: Subscription
    member_count: int
    pending_invitations: int | None  # None when the caller may not see invitations
    role_counts: dict[str, int]


class Member(BaseModel):
    user_id: str
    email: str
    full_name: str | None
    avatar_url: str | None
    role: OrgRole
    joined_at: datetime


class MemberUpdate(BaseModel):
    role: OrgRole


class Invitation(BaseModel):
    id: str
    email: str
    role: OrgRole
    invited_by_email: str | None
    expires_at: datetime
    created_at: datetime


class InvitationCreate(BaseModel):
    email: EmailStr
    role: OrgRole = OrgRole.EMPLOYEE


class InvitationCreated(Invitation):
    # Returned once at creation. Only a hash is stored, so it cannot be shown again.
    accept_url: str


class InvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class AcceptedInvitation(BaseModel):
    organization_slug: str


class AuditEntry(BaseModel):
    id: int
    action: str
    actor_email: str | None
    target_type: str | None
    target_id: str | None
    metadata: dict[str, Any]
    created_at: datetime
