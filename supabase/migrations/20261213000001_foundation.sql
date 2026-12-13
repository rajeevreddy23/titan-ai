-- TITAN AI, Phase 1: product foundation.
-- Users, organizations, membership and roles, invitations, configurable plans,
-- subscriptions and audit logs. Every organization-owned table is protected by
-- row-level security keyed on organization membership.

create extension if not exists pgcrypto with schema extensions;

-- ---------------------------------------------------------------------------
-- Types
-- ---------------------------------------------------------------------------

-- Organization-scoped roles, highest first. "Super Admin" is a platform-level
-- flag on public.users, not an organization role.
create type public.org_role as enum ('owner', 'admin', 'manager', 'employee', 'viewer');

create type public.subscription_status as enum (
  'trialing', 'active', 'past_due', 'canceled', 'incomplete'
);

-- Numeric rank so policies can say "at least manager".
create or replace function public.org_role_rank(r public.org_role)
returns int
language sql
immutable
set search_path = ''
as $$
  select case r
    when 'owner' then 50
    when 'admin' then 40
    when 'manager' then 30
    when 'employee' then 20
    when 'viewer' then 10
  end;
$$;

-- ---------------------------------------------------------------------------
-- Tables
-- ---------------------------------------------------------------------------

-- Public profile for each Supabase Auth user.
create table public.users (
  id uuid primary key references auth.users (id) on delete cascade,
  email text not null,
  full_name text,
  avatar_url text,
  is_super_admin boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Subscription plans. Limits live here as data, never hardcoded in the app.
create table public.plans (
  id text primary key,
  name text not null,
  description text not null default '',
  price_monthly_cents integer,            -- null means "contact sales"
  limits jsonb not null default '{}'::jsonb,
  features jsonb not null default '[]'::jsonb,
  is_active boolean not null default true,
  sort_order integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null check (char_length(name) between 2 and 80),
  slug text not null unique check (slug ~ '^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$'),
  created_by uuid references public.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.organization_members (
  organization_id uuid not null references public.organizations (id) on delete cascade,
  user_id uuid not null references public.users (id) on delete cascade,
  role public.org_role not null default 'employee',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (organization_id, user_id)
);
create index organization_members_user_idx on public.organization_members (user_id);

create table public.invitations (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  email text not null check (position('@' in email) > 1),
  role public.org_role not null default 'employee' check (role <> 'owner'),
  token_hash text not null unique,       -- sha256 of the token; the token itself is never stored
  invited_by uuid references public.users (id) on delete set null,
  expires_at timestamptz not null default now() + interval '7 days',
  accepted_at timestamptz,
  accepted_by uuid references public.users (id) on delete set null,
  revoked_at timestamptz,
  created_at timestamptz not null default now()
);
create index invitations_org_idx on public.invitations (organization_id);
create unique index invitations_pending_email_idx
  on public.invitations (organization_id, lower(email))
  where accepted_at is null and revoked_at is null;

create table public.subscriptions (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null unique references public.organizations (id) on delete cascade,
  plan_id text not null references public.plans (id),
  status public.subscription_status not null default 'active',
  current_period_start timestamptz not null default now(),
  current_period_end timestamptz,
  provider text,                         -- e.g. 'stripe' once billing is wired
  provider_reference text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.audit_logs (
  id bigint generated always as identity primary key,
  organization_id uuid references public.organizations (id) on delete cascade,
  actor_id uuid references public.users (id) on delete set null,
  action text not null,
  target_type text,
  target_id text,
  metadata jsonb not null default '{}'::jsonb,
  ip_address inet,
  user_agent text,
  created_at timestamptz not null default now()
);
create index audit_logs_org_created_idx on public.audit_logs (organization_id, created_at desc);

-- ---------------------------------------------------------------------------
-- Helpers
-- ---------------------------------------------------------------------------

create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

create trigger users_updated_at before update on public.users
  for each row execute function public.set_updated_at();
create trigger plans_updated_at before update on public.plans
  for each row execute function public.set_updated_at();
create trigger organizations_updated_at before update on public.organizations
  for each row execute function public.set_updated_at();
create trigger organization_members_updated_at before update on public.organization_members
  for each row execute function public.set_updated_at();
create trigger subscriptions_updated_at before update on public.subscriptions
  for each row execute function public.set_updated_at();

-- Caller's role in an organization, or null. SECURITY DEFINER so policies can
-- call it without recursing into organization_members' own policies.
create or replace function public.current_org_role(org uuid)
returns public.org_role
language sql
stable
security definer
set search_path = ''
as $$
  select m.role
  from public.organization_members m
  where m.organization_id = org and m.user_id = auth.uid();
$$;

create or replace function public.has_org_role(org uuid, min_role public.org_role)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select coalesce(
    public.org_role_rank(public.current_org_role(org)) >= public.org_role_rank(min_role),
    false
  );
$$;

create or replace function public.is_org_member(org uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select public.current_org_role(org) is not null;
$$;

create or replace function public.is_super_admin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select coalesce((select u.is_super_admin from public.users u where u.id = auth.uid()), false);
$$;

-- Do two users share any organization? Used so members can see each other's profile.
create or replace function public.shares_org_with(other uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.organization_members a
    join public.organization_members b on a.organization_id = b.organization_id
    where a.user_id = auth.uid() and b.user_id = other
  );
$$;

-- Mirror new auth users into public.users.
create or replace function public.handle_new_auth_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.users (id, email, full_name, avatar_url)
  values (
    new.id,
    coalesce(new.email, ''),
    nullif(new.raw_user_meta_data ->> 'full_name', ''),
    nullif(new.raw_user_meta_data ->> 'avatar_url', '')
  )
  on conflict (id) do nothing;
  return new;
end;
$$;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_auth_user();

-- An organization must always keep at least one owner.
create or replace function public.protect_last_owner()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  remaining int;
begin
  if old.role = 'owner' and (tg_op = 'DELETE' or new.role <> 'owner') then
    select count(*) into remaining
    from public.organization_members
    where organization_id = old.organization_id
      and role = 'owner'
      and user_id <> old.user_id;
    -- Allow the cascade when the whole organization is being deleted.
    if remaining = 0 and exists (select 1 from public.organizations where id = old.organization_id) then
      raise exception 'An organization must keep at least one owner'
        using errcode = 'P0001', hint = 'last_owner';
    end if;
  end if;
  return coalesce(new, old);
end;
$$;

create trigger organization_members_protect_last_owner
  before update or delete on public.organization_members
  for each row execute function public.protect_last_owner();

-- ---------------------------------------------------------------------------
-- RPCs (the only write paths for org creation and invite acceptance)
-- ---------------------------------------------------------------------------

-- Create an organization owned by the caller, on the default plan.
create or replace function public.create_organization(org_name text, org_slug text)
returns public.organizations
language plpgsql
security definer
set search_path = ''
as $$
declare
  uid uuid := auth.uid();
  org public.organizations;
begin
  if uid is null then
    raise exception 'Not authenticated' using errcode = '28000';
  end if;

  insert into public.organizations (name, slug, created_by)
  values (trim(org_name), lower(trim(org_slug)), uid)
  returning * into org;

  insert into public.organization_members (organization_id, user_id, role)
  values (org.id, uid, 'owner');

  insert into public.subscriptions (organization_id, plan_id, status)
  values (org.id, 'free', 'active');

  return org;
end;
$$;

-- Accept an invitation addressed to the caller's email.
create or replace function public.accept_invitation(invite_token text)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  uid uuid := auth.uid();
  caller_email text;
  inv public.invitations;
begin
  if uid is null then
    raise exception 'Not authenticated' using errcode = '28000';
  end if;

  select email into caller_email from public.users where id = uid;

  select * into inv
  from public.invitations
  where token_hash = encode(extensions.digest(invite_token, 'sha256'), 'hex')
  for update;

  if inv.id is null or inv.revoked_at is not null or inv.accepted_at is not null
     or inv.expires_at < now() then
    raise exception 'Invitation is invalid or has expired' using errcode = 'P0002';
  end if;

  if lower(inv.email) <> lower(caller_email) then
    raise exception 'Invitation was sent to a different email address' using errcode = '42501';
  end if;

  insert into public.organization_members (organization_id, user_id, role)
  values (inv.organization_id, uid, inv.role)
  on conflict (organization_id, user_id) do nothing;

  update public.invitations
  set accepted_at = now(), accepted_by = uid
  where id = inv.id;

  return inv.organization_id;
end;
$$;

revoke execute on function public.create_organization(text, text) from public, anon;
revoke execute on function public.accept_invitation(text) from public, anon;
grant execute on function public.create_organization(text, text) to authenticated;
grant execute on function public.accept_invitation(text) to authenticated;

-- ---------------------------------------------------------------------------
-- Row-level security
-- ---------------------------------------------------------------------------

alter table public.users enable row level security;
alter table public.plans enable row level security;
alter table public.organizations enable row level security;
alter table public.organization_members enable row level security;
alter table public.invitations enable row level security;
alter table public.subscriptions enable row level security;
alter table public.audit_logs enable row level security;

-- users
create policy users_select on public.users for select to authenticated
  using (id = auth.uid() or public.shares_org_with(id) or public.is_super_admin());
create policy users_update_self on public.users for update to authenticated
  using (id = auth.uid())
  with check (id = auth.uid());
-- Users cannot promote themselves to super admin.
revoke update on public.users from authenticated;
grant update (full_name, avatar_url) on public.users to authenticated;

-- plans: public catalogue, read-only for clients.
create policy plans_select on public.plans for select to anon, authenticated
  using (is_active or public.is_super_admin());

-- organizations
create policy organizations_select on public.organizations for select to authenticated
  using (public.is_org_member(id) or public.is_super_admin());
create policy organizations_update on public.organizations for update to authenticated
  using (public.has_org_role(id, 'admin'))
  with check (public.has_org_role(id, 'admin'));
create policy organizations_delete on public.organizations for delete to authenticated
  using (public.has_org_role(id, 'owner'));
-- Inserts go through create_organization().

-- organization_members
create policy members_select on public.organization_members for select to authenticated
  using (public.is_org_member(organization_id) or public.is_super_admin());
-- Admins manage members below admin; only owners may touch owners and admins.
create policy members_update on public.organization_members for update to authenticated
  using (
    public.has_org_role(organization_id, 'owner')
    or (public.has_org_role(organization_id, 'admin') and role not in ('owner', 'admin'))
  )
  with check (
    public.has_org_role(organization_id, 'owner')
    or (public.has_org_role(organization_id, 'admin') and role not in ('owner', 'admin'))
  );
create policy members_delete on public.organization_members for delete to authenticated
  using (
    user_id = auth.uid()   -- anyone may leave (last-owner trigger still applies)
    or public.has_org_role(organization_id, 'owner')
    or (public.has_org_role(organization_id, 'admin') and role not in ('owner', 'admin'))
  );
-- Inserts go through create_organization() and accept_invitation().

-- invitations
create policy invitations_select on public.invitations for select to authenticated
  using (public.has_org_role(organization_id, 'admin'));
create policy invitations_insert on public.invitations for insert to authenticated
  with check (
    public.has_org_role(organization_id, 'owner')
    or (public.has_org_role(organization_id, 'admin') and role <> 'admin')
  );
create policy invitations_update on public.invitations for update to authenticated
  using (public.has_org_role(organization_id, 'admin'))
  with check (public.has_org_role(organization_id, 'admin'));

-- subscriptions: readable by members; changed only by the billing backend.
create policy subscriptions_select on public.subscriptions for select to authenticated
  using (public.is_org_member(organization_id) or public.is_super_admin());

-- audit_logs: readable by admins; written only by the backend.
create policy audit_logs_select on public.audit_logs for select to authenticated
  using (
    (organization_id is not null and public.has_org_role(organization_id, 'admin'))
    or public.is_super_admin()
  );

grant usage on schema public to anon, authenticated;
grant select on public.plans to anon, authenticated;
grant select on public.users, public.organizations, public.organization_members,
  public.invitations, public.subscriptions, public.audit_logs to authenticated;
grant update, delete on public.organizations to authenticated;
grant update, delete on public.organization_members to authenticated;
grant insert, update on public.invitations to authenticated;
