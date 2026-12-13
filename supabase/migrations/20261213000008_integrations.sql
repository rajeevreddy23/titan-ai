-- Phase 9: Integrations. Credentials live in a separate table that only the
-- backend (service role) can read; clients never see tokens, even encrypted.
create table public.integrations (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  provider text not null,
  label text not null,
  status text not null default 'connected' check (status in ('connected', 'error', 'disconnected')),
  account text,                                   -- e.g. GitHub login, Slack workspace, Gmail address
  config jsonb not null default '{}'::jsonb,      -- non-secret settings (shop domain, base URL)
  scopes text[] not null default '{}',
  last_error text,
  last_used_at timestamptz,
  connected_by uuid references public.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, provider, label)
);
create index integrations_org_idx on public.integrations (organization_id);
create trigger integrations_updated_at before update on public.integrations
  for each row execute function public.set_updated_at();

create table public.integration_secrets (
  integration_id uuid primary key references public.integrations (id) on delete cascade,
  ciphertext text not null,                       -- Fernet token of the JSON credentials
  expires_at timestamptz                          -- OAuth access-token expiry, when known
);

create table public.integration_activity (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  integration_id uuid references public.integrations (id) on delete set null,
  provider text not null,
  action text not null,
  access text not null check (access in ('read', 'write', 'external', 'high_impact', 'admin')),
  status text not null check (status in ('success', 'failed')),
  detail text not null default '',
  agent_id uuid references public.agents (id) on delete set null,
  task_id uuid references public.tasks (id) on delete set null,
  user_id uuid references public.users (id) on delete set null,
  created_at timestamptz not null default now()
);
create index integration_activity_org_idx on public.integration_activity (organization_id, created_at desc);

-- OAuth "state" values for in-flight authorizations (PKCE verifier included).
create table public.oauth_states (
  state text primary key,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  provider text not null,
  label text not null,
  user_id uuid not null references public.users (id) on delete cascade,
  code_verifier text not null,
  created_at timestamptz not null default now()
);

alter table public.integrations enable row level security;
alter table public.integration_secrets enable row level security;
alter table public.integration_activity enable row level security;
alter table public.oauth_states enable row level security;

create policy integrations_select on public.integrations for select to authenticated
  using (public.has_org_role(organization_id, 'viewer'));
create policy integration_activity_select on public.integration_activity for select to authenticated
  using (public.has_org_role(organization_id, 'viewer'));

-- Writes go through the API after its own role checks (admin+ to connect).
grant select on public.integrations, public.integration_activity to authenticated;

-- Plan limit for connected integrations (-1 = unlimited).
update public.plans set limits = limits || jsonb_build_object('integrations',
  case id when 'free' then 2 when 'pro' then 10 when 'business' then 50 else -1 end);
