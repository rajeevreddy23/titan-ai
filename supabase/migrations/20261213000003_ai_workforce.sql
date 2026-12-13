-- TITAN AI, Phases 2-4: AI infrastructure, agent architecture and task execution.

-- ---------------------------------------------------------------------------
-- Phase 2: models, usage and cost tracking
-- ---------------------------------------------------------------------------

-- Model catalogue. Prices are list prices per million tokens and are used only
-- for clearly labelled cost *estimates*.
create table public.ai_models (
  id text primary key,                     -- the provider's model id
  provider text not null check (provider in ('anthropic', 'gemini', 'demo')),
  label text not null,
  description text not null default '',
  input_price_per_mtok numeric(10, 4),     -- null: price not configured, no estimate shown
  output_price_per_mtok numeric(10, 4),
  context_window integer,
  supports_tools boolean not null default true,
  supports_web_search boolean not null default false,
  is_default boolean not null default false,
  is_active boolean not null default true,
  sort_order integer not null default 0
);

insert into public.ai_models
  (id, provider, label, description, input_price_per_mtok, output_price_per_mtok, context_window, supports_web_search, is_default, sort_order)
values
  ('claude-opus-5-5', 'anthropic', 'Claude Opus 5.5', 'Most capable default for planning, research and complex work.', 4, 20, 1000000, true, true, 10),
  ('claude-sonnet-5-5', 'anthropic', 'Claude Sonnet 5.5', 'Fast and capable for everyday agent work.', 2, 10, 1000000, true, false, 20),
  ('claude-haiku-5-5', 'anthropic', 'Claude Haiku 5.5', 'Lowest cost for simple, high-volume tasks.', 0.10, 0.50, 1000000, true, false, 30),
  ('gemini-4-argon', 'gemini', 'Gemini 4 Argon', 'Alternative provider for reasoning tasks. Set its price here to enable cost estimates.', null, null, null, false, false, 40),
  ('gemini-3.8-flash', 'gemini', 'Gemini 3.8 Flash', 'Alternative provider, fast. Set its price here to enable cost estimates.', null, null, null, false, false, 50),
  ('titan-demo', 'demo', 'Demo model (offline)', 'Deterministic placeholder used when no model API key is configured. Outputs are not real AI results.', 0, 0, null, false, false, 90);

-- ---------------------------------------------------------------------------
-- Phase 3: agents
-- ---------------------------------------------------------------------------

create type public.agent_department as enum (
  'command', 'research', 'engineering', 'data', 'marketing', 'operations',
  'customer_experience', 'quality_security', 'custom'
);

create type public.tool_access as enum ('read', 'write', 'external', 'high_impact');

-- Prebuilt employee templates shown in the marketplace (global, read-only).
create table public.agent_templates (
  slug text primary key,
  name text not null,
  department public.agent_department not null,
  designation text not null,
  description text not null,
  system_instructions text not null,
  default_model text not null references public.ai_models (id),
  default_tools text[] not null default '{}',
  avatar text not null default 'bot',
  sort_order integer not null default 0
);

create table public.agents (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  template_slug text references public.agent_templates (slug) on delete set null,
  name text not null check (char_length(name) between 2 and 80),
  avatar text not null default 'bot',
  department public.agent_department not null default 'custom',
  designation text not null default '' check (char_length(designation) <= 120),
  description text not null default '' check (char_length(description) <= 2000),
  system_instructions text not null check (char_length(system_instructions) between 10 and 20000),
  model text not null references public.ai_models (id),
  effort text not null default 'medium' check (effort in ('low', 'medium', 'high', 'xhigh', 'max')),
  knowledge_scopes text[] not null default '{organization}',   -- which memory scopes it may read
  max_execution_seconds integer not null default 300 check (max_execution_seconds between 10 and 3600),
  max_steps integer not null default 12 check (max_steps between 1 and 50),
  max_tokens_per_task integer not null default 200000 check (max_tokens_per_task between 1000 and 5000000),
  is_active boolean not null default true,
  is_system boolean not null default false,  -- Commander / QA: cannot be deleted
  created_by uuid references public.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index agents_org_idx on public.agents (organization_id);
create unique index agents_org_system_template_idx on public.agents (organization_id, template_slug) where is_system;
create trigger agents_updated_at before update on public.agents
  for each row execute function public.set_updated_at();

-- Tools enabled for an agent. Tools not listed here cannot be called.
create table public.agent_tools (
  agent_id uuid not null references public.agents (id) on delete cascade,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  tool_name text not null,
  config jsonb not null default '{}'::jsonb,
  primary key (agent_id, tool_name)
);

-- Permission grants above the read-only default.
create table public.agent_permissions (
  agent_id uuid not null references public.agents (id) on delete cascade,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  access public.tool_access not null,
  requires_approval boolean not null default true,
  primary key (agent_id, access)
);

-- ---------------------------------------------------------------------------
-- Phase 4: projects, tasks and execution
-- ---------------------------------------------------------------------------

create table public.projects (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  name text not null check (char_length(name) between 1 and 200),
  description text not null default '',
  status text not null default 'active' check (status in ('active', 'archived')),
  created_by uuid references public.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index projects_org_idx on public.projects (organization_id, created_at desc);
create trigger projects_updated_at before update on public.projects
  for each row execute function public.set_updated_at();

create type public.task_status as enum (
  'pending', 'planning', 'assigned', 'running', 'waiting_for_approval',
  'completed', 'failed', 'cancelled'
);

create type public.task_kind as enum ('objective', 'step', 'verification', 'synthesis', 'workflow_node');

create table public.tasks (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  project_id uuid references public.projects (id) on delete set null,
  parent_id uuid references public.tasks (id) on delete cascade,   -- root objective for sub-tasks
  workflow_run_id uuid,                                            -- set for workflow executions
  kind public.task_kind not null default 'step',
  plan_key text,                                                   -- the planner's id for this step
  title text not null,
  description text not null default '',
  expected_output text not null default '',
  agent_id uuid references public.agents (id) on delete set null,
  status public.task_status not null default 'pending',
  input jsonb not null default '{}'::jsonb,
  output jsonb,
  output_text text,
  error text,
  attempts integer not null default 0,
  max_retries integer not null default 2,
  tokens_used integer not null default 0,
  created_by uuid references public.users (id) on delete set null,
  created_at timestamptz not null default now(),
  started_at timestamptz,
  completed_at timestamptz,
  updated_at timestamptz not null default now()
);
create index tasks_org_created_idx on public.tasks (organization_id, created_at desc);
create index tasks_parent_idx on public.tasks (parent_id);
create index tasks_agent_idx on public.tasks (agent_id);
create trigger tasks_updated_at before update on public.tasks
  for each row execute function public.set_updated_at();

create table public.task_dependencies (
  task_id uuid not null references public.tasks (id) on delete cascade,
  depends_on_id uuid not null references public.tasks (id) on delete cascade,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  primary key (task_id, depends_on_id),
  check (task_id <> depends_on_id)
);
create index task_dependencies_dep_idx on public.task_dependencies (depends_on_id);

-- One attempt of one agent on one task. state holds the resumable conversation.
create table public.agent_executions (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  task_id uuid not null references public.tasks (id) on delete cascade,
  agent_id uuid references public.agents (id) on delete set null,
  model text not null,
  status text not null default 'running' check (status in ('running', 'paused', 'completed', 'failed', 'cancelled')),
  attempt integer not null default 1,
  steps integer not null default 0,
  input_tokens integer not null default 0,
  output_tokens integer not null default 0,
  state jsonb not null default '{}'::jsonb,
  error text,
  started_at timestamptz not null default now(),
  completed_at timestamptz
);
create index agent_executions_task_idx on public.agent_executions (task_id);

create table public.execution_logs (
  id bigint generated always as identity primary key,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  root_task_id uuid references public.tasks (id) on delete cascade,
  task_id uuid references public.tasks (id) on delete cascade,
  agent_id uuid references public.agents (id) on delete set null,
  level text not null default 'info' check (level in ('debug', 'info', 'warning', 'error')),
  event text not null,           -- plan.created, task.started, tool.called, handoff, approval.requested ...
  message text not null,
  data jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index execution_logs_root_idx on public.execution_logs (root_task_id, id);
create index execution_logs_org_idx on public.execution_logs (organization_id, id desc);

create table public.approval_requests (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  task_id uuid references public.tasks (id) on delete cascade,
  execution_id uuid references public.agent_executions (id) on delete cascade,
  agent_id uuid references public.agents (id) on delete set null,
  tool_name text not null,
  tool_input jsonb not null default '{}'::jsonb,
  access public.tool_access not null,
  summary text not null,
  status text not null default 'pending' check (status in ('pending', 'approved', 'rejected', 'expired')),
  decided_by uuid references public.users (id) on delete set null,
  decided_at timestamptz,
  decision_note text,
  created_at timestamptz not null default now()
);
create index approval_requests_org_status_idx on public.approval_requests (organization_id, status, created_at desc);

create table public.notifications (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  user_id uuid references public.users (id) on delete cascade,     -- null: every member
  kind text not null,
  title text not null,
  body text not null default '',
  link text,
  read_by uuid[] not null default '{}',
  created_at timestamptz not null default now()
);
create index notifications_org_idx on public.notifications (organization_id, created_at desc);

create table public.generated_files (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  task_id uuid references public.tasks (id) on delete set null,
  root_task_id uuid references public.tasks (id) on delete set null,
  project_id uuid references public.projects (id) on delete set null,
  agent_id uuid references public.agents (id) on delete set null,
  name text not null check (char_length(name) between 1 and 200),
  mime_type text not null,
  size_bytes integer not null,
  storage_backend text not null default 'database',
  storage_path text not null,
  created_at timestamptz not null default now()
);
create index generated_files_org_idx on public.generated_files (organization_id, created_at desc);

-- Blob store used when Supabase Storage is not configured (local development).
create table public.file_blobs (
  path text primary key,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  content bytea not null,
  created_at timestamptz not null default now()
);

create table public.usage_records (
  id bigint generated always as identity primary key,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  agent_id uuid references public.agents (id) on delete set null,
  task_id uuid references public.tasks (id) on delete set null,
  provider text not null,
  model text not null,
  input_tokens integer not null default 0,
  output_tokens integer not null default 0,
  cache_read_tokens integer not null default 0,
  web_searches integer not null default 0,
  estimated_cost_usd numeric(12, 6),          -- null when the model has no configured price
  created_at timestamptz not null default now()
);
create index usage_records_org_created_idx on public.usage_records (organization_id, created_at desc);

-- Durable background job queue (claimed with FOR UPDATE SKIP LOCKED).
create table public.jobs (
  id bigint generated always as identity primary key,
  organization_id uuid references public.organizations (id) on delete cascade,
  kind text not null,
  payload jsonb not null default '{}'::jsonb,
  status text not null default 'queued' check (status in ('queued', 'running', 'done', 'failed')),
  run_at timestamptz not null default now(),
  attempts integer not null default 0,
  locked_by text,
  locked_at timestamptz,
  last_error text,
  created_at timestamptz not null default now()
);
create index jobs_ready_idx on public.jobs (run_at) where status = 'queued';

-- ---------------------------------------------------------------------------
-- Row-level security
-- ---------------------------------------------------------------------------

alter table public.ai_models enable row level security;
alter table public.agent_templates enable row level security;
alter table public.agents enable row level security;
alter table public.agent_tools enable row level security;
alter table public.agent_permissions enable row level security;
alter table public.projects enable row level security;
alter table public.tasks enable row level security;
alter table public.task_dependencies enable row level security;
alter table public.agent_executions enable row level security;
alter table public.execution_logs enable row level security;
alter table public.approval_requests enable row level security;
alter table public.notifications enable row level security;
alter table public.generated_files enable row level security;
alter table public.file_blobs enable row level security;
alter table public.usage_records enable row level security;
alter table public.jobs enable row level security;   -- no client policies: backend only

create policy ai_models_select on public.ai_models for select to anon, authenticated using (is_active);
create policy agent_templates_select on public.agent_templates for select to anon, authenticated using (true);

-- Members read everything in their organization.
do $$
declare t text;
begin
  foreach t in array array['agents', 'agent_tools', 'agent_permissions', 'projects', 'tasks',
    'task_dependencies', 'agent_executions', 'execution_logs', 'approval_requests',
    'generated_files', 'file_blobs', 'usage_records']
  loop
    execute format(
      'create policy %I on public.%I for select to authenticated using (public.is_org_member(organization_id))',
      t || '_select', t);
  end loop;
end $$;

-- Managers and above configure the workforce.
do $$
declare t text;
begin
  foreach t in array array['agents', 'agent_tools', 'agent_permissions']
  loop
    execute format(
      'create policy %I on public.%I for all to authenticated
         using (public.has_org_role(organization_id, ''manager''))
         with check (public.has_org_role(organization_id, ''manager''))',
      t || '_write', t);
  end loop;
end $$;

-- Employees and above create projects and objectives; viewers only read.
create policy projects_write on public.projects for all to authenticated
  using (public.has_org_role(organization_id, 'employee'))
  with check (public.has_org_role(organization_id, 'employee'));
create policy tasks_insert on public.tasks for insert to authenticated
  with check (public.has_org_role(organization_id, 'employee') and created_by = auth.uid());
create policy tasks_update on public.tasks for update to authenticated
  using (public.has_org_role(organization_id, 'employee'))
  with check (public.has_org_role(organization_id, 'employee'));

-- Managers decide approvals.
create policy approval_requests_update on public.approval_requests for update to authenticated
  using (public.has_org_role(organization_id, 'manager'))
  with check (public.has_org_role(organization_id, 'manager'));

create policy notifications_select on public.notifications for select to authenticated
  using (public.is_org_member(organization_id) and (user_id is null or user_id = auth.uid()));
create policy notifications_update on public.notifications for update to authenticated
  using (public.is_org_member(organization_id) and (user_id is null or user_id = auth.uid()))
  with check (public.is_org_member(organization_id));

create policy generated_files_write on public.generated_files for update to authenticated
  using (public.has_org_role(organization_id, 'employee'))
  with check (public.has_org_role(organization_id, 'employee'));
create policy generated_files_delete on public.generated_files for delete to authenticated
  using (public.has_org_role(organization_id, 'employee'));

grant select on public.ai_models, public.agent_templates to anon, authenticated;
grant select on public.agents, public.agent_tools, public.agent_permissions, public.projects, public.tasks,
  public.task_dependencies, public.agent_executions, public.execution_logs, public.approval_requests,
  public.notifications, public.generated_files, public.file_blobs, public.usage_records to authenticated;
grant insert, update, delete on public.agents, public.agent_tools, public.agent_permissions, public.projects
  to authenticated;
grant insert, update on public.tasks to authenticated;
grant update on public.approval_requests, public.notifications, public.generated_files to authenticated;
grant delete on public.generated_files to authenticated;
