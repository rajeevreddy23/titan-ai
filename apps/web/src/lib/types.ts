export type OrgRole = "owner" | "admin" | "manager" | "employee" | "viewer";

export const ROLE_RANK: Record<OrgRole, number> = {
  owner: 50,
  admin: 40,
  manager: 30,
  employee: 20,
  viewer: 10,
};

export const ROLE_LABEL: Record<OrgRole, string> = {
  owner: "Owner",
  admin: "Admin",
  manager: "Manager",
  employee: "Employee",
  viewer: "Viewer",
};

export function atLeast(role: OrgRole, minimum: OrgRole) {
  return ROLE_RANK[role] >= ROLE_RANK[minimum];
}

export function canManageRole(actor: OrgRole, target: OrgRole) {
  if (actor === "owner") return true;
  return actor === "admin" && ROLE_RANK[target] < ROLE_RANK.admin;
}

export type Profile = {
  id: string;
  email: string;
  full_name: string | null;
  avatar_url: string | null;
  is_super_admin: boolean;
};

export type Plan = {
  id: string;
  name: string;
  description: string;
  price_monthly_cents: number | null;
  limits: Record<string, number>;
  features: string[];
};

export type OrgSummary = {
  id: string;
  name: string;
  slug: string;
  role: OrgRole;
  created_at: string;
};

export type OrgOverview = {
  organization: OrgSummary;
  subscription: {
    plan: Plan;
    status: string;
    current_period_start: string;
    current_period_end: string | null;
  };
  member_count: number;
  pending_invitations: number | null;
  role_counts: Partial<Record<OrgRole, number>>;
};

export type Member = {
  user_id: string;
  email: string;
  full_name: string | null;
  avatar_url: string | null;
  role: OrgRole;
  joined_at: string;
};

export type Invitation = {
  id: string;
  email: string;
  role: OrgRole;
  invited_by_email: string | null;
  expires_at: string;
  created_at: string;
};

export type AuditEntry = {
  id: number;
  action: string;
  actor_email: string | null;
  target_type: string | null;
  target_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
};
