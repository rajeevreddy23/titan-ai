-- TITAN AI, Phase 6: Workflow Studio.
-- A workflow is a graph of nodes and edges. Each run creates a root task plus one
-- task per node, so runs reuse the execution engine, live logs and approvals.

create table public.workflows (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  name text not null check (char_length(name) between 1 and 120),
  description text not null default '' check (char_length(description) <= 2000),
  status text not null default 'draft' check (status in ('draft', 'active')),
  schedule_cron text check (schedule_cron is null or char_length(schedule_cron) <= 100),
  schedule_timezone text not null default 'UTC',
  next_run_at timestamptz,
  last_run_at timestamptz,
  template_slug text,
  created_by uuid references public.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index workflows_org_idx on public.workflows (organization_id, updated_at desc);
create index workflows_due_idx on public.workflows (next_run_at) where status = 'active' and schedule_cron is not null;
create trigger workflows_updated_at before update on public.workflows
  for each row execute function public.set_updated_at();

create table public.workflow_nodes (
  id uuid primary key default gen_random_uuid(),
  workflow_id uuid not null references public.workflows (id) on delete cascade,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  key text not null check (key ~ '^[a-zA-Z0-9_-]{1,40}$'),
  type text not null check (type in ('trigger', 'agent', 'research', 'data', 'document', 'api',
                                     'condition', 'approval', 'notification', 'output')),
  label text not null check (char_length(label) between 1 and 120),
  config jsonb not null default '{}'::jsonb,
  position_x double precision not null default 0,
  position_y double precision not null default 0,
  unique (workflow_id, key)
);

create table public.workflow_edges (
  id uuid primary key default gen_random_uuid(),
  workflow_id uuid not null references public.workflows (id) on delete cascade,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  source_key text not null,
  target_key text not null,
  branch text check (branch is null or branch in ('true', 'false')),
  unique (workflow_id, source_key, target_key),
  check (source_key <> target_key)
);

create table public.workflow_runs (
  id uuid primary key default gen_random_uuid(),
  workflow_id uuid not null references public.workflows (id) on delete cascade,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  root_task_id uuid references public.tasks (id) on delete set null,
  trigger text not null check (trigger in ('manual', 'schedule')),
  input text not null default '',
  created_by uuid references public.users (id) on delete set null,
  created_at timestamptz not null default now()
);
create index workflow_runs_workflow_idx on public.workflow_runs (workflow_id, created_at desc);

alter table public.tasks
  add constraint tasks_workflow_run_fk foreign key (workflow_run_id) references public.workflow_runs (id) on delete set null;

alter table public.workflows enable row level security;
alter table public.workflow_nodes enable row level security;
alter table public.workflow_edges enable row level security;
alter table public.workflow_runs enable row level security;

do $$
declare t text;
begin
  foreach t in array array['workflows', 'workflow_nodes', 'workflow_edges', 'workflow_runs']
  loop
    execute format(
      'create policy %I on public.%I for select to authenticated using (public.is_org_member(organization_id))',
      t || '_select', t);
  end loop;
  foreach t in array array['workflows', 'workflow_nodes', 'workflow_edges']
  loop
    execute format(
      'create policy %I on public.%I for all to authenticated
         using (public.has_org_role(organization_id, ''manager''))
         with check (public.has_org_role(organization_id, ''manager''))',
      t || '_write', t);
  end loop;
end $$;

create policy workflow_runs_insert on public.workflow_runs for insert to authenticated
  with check (public.has_org_role(organization_id, 'employee') and created_by = auth.uid());

grant select, insert, update, delete on public.workflows, public.workflow_nodes, public.workflow_edges to authenticated;
grant select, insert on public.workflow_runs to authenticated;
