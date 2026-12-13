-- TITAN AI, Phase 7: Knowledge Center and memory.
-- Sources are uploaded documents, notes and web pages, split into chunks. Chunks always
-- have full-text search; they also get an embedding when an embedding provider is configured.

create extension if not exists vector with schema extensions;

create type public.knowledge_scope as enum ('organization', 'project', 'agent', 'user');

create table public.knowledge_sources (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  scope public.knowledge_scope not null default 'organization',
  project_id uuid references public.projects (id) on delete cascade,
  agent_id uuid references public.agents (id) on delete cascade,
  owner_user_id uuid references public.users (id) on delete cascade,
  name text not null check (char_length(name) between 1 and 200),
  kind text not null check (kind in ('file', 'text', 'url')),
  mime_type text not null default 'text/plain',
  size_bytes bigint not null default 0,
  source_url text,
  storage_backend text,
  storage_path text,
  status text not null default 'pending' check (status in ('pending', 'processing', 'ready', 'failed')),
  error text,
  chunk_count integer not null default 0,
  embedded boolean not null default false,
  created_by uuid references public.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check (scope <> 'project' or project_id is not null),
  check (scope <> 'agent' or agent_id is not null),
  check (scope <> 'user' or owner_user_id is not null)
);
create index knowledge_sources_org_idx on public.knowledge_sources (organization_id, created_at desc);
create trigger knowledge_sources_updated_at before update on public.knowledge_sources
  for each row execute function public.set_updated_at();

create table public.knowledge_chunks (
  id uuid primary key default gen_random_uuid(),
  source_id uuid not null references public.knowledge_sources (id) on delete cascade,
  organization_id uuid not null references public.organizations (id) on delete cascade,
  ord integer not null,
  content text not null,
  embedding extensions.vector(768),
  tsv tsvector generated always as (to_tsvector('english', content)) stored
);
create index knowledge_chunks_source_idx on public.knowledge_chunks (source_id, ord);
create index knowledge_chunks_tsv_idx on public.knowledge_chunks using gin (tsv);
create index knowledge_chunks_embedding_idx on public.knowledge_chunks
  using hnsw (embedding extensions.vector_cosine_ops);

-- Facts AI employees chose to remember, and task context they can recall later.
create table public.memory_records (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  scope text not null check (scope in ('organization', 'project', 'agent', 'user', 'task')),
  project_id uuid references public.projects (id) on delete cascade,
  agent_id uuid references public.agents (id) on delete cascade,
  user_id uuid references public.users (id) on delete cascade,
  task_id uuid references public.tasks (id) on delete cascade,
  content text not null check (char_length(content) between 1 and 4000),
  embedding extensions.vector(768),
  tsv tsvector generated always as (to_tsvector('english', content)) stored,
  created_by_agent uuid references public.agents (id) on delete set null,
  created_at timestamptz not null default now()
);
create index memory_records_org_idx on public.memory_records (organization_id, created_at desc);
create index memory_records_tsv_idx on public.memory_records using gin (tsv);

alter table public.knowledge_sources enable row level security;
alter table public.knowledge_chunks enable row level security;
alter table public.memory_records enable row level security;

-- Members read organization, project and agent knowledge; user-scoped sources only by their owner.
create policy knowledge_sources_select on public.knowledge_sources for select to authenticated
  using (public.is_org_member(organization_id) and (scope <> 'user' or owner_user_id = auth.uid()));
create policy knowledge_sources_insert on public.knowledge_sources for insert to authenticated
  with check (public.has_org_role(organization_id, 'employee') and created_by = auth.uid()
              and (scope <> 'user' or owner_user_id = auth.uid()));
create policy knowledge_sources_delete on public.knowledge_sources for delete to authenticated
  using (public.has_org_role(organization_id, 'manager') or created_by = auth.uid());
create policy knowledge_chunks_select on public.knowledge_chunks for select to authenticated
  using (exists (select 1 from public.knowledge_sources s where s.id = source_id));
create policy memory_records_select on public.memory_records for select to authenticated
  using (public.is_org_member(organization_id) and (scope <> 'user' or user_id = auth.uid()));
create policy memory_records_delete on public.memory_records for delete to authenticated
  using (public.has_org_role(organization_id, 'manager'));

grant select, insert, delete on public.knowledge_sources to authenticated;
grant select on public.knowledge_chunks to authenticated;
grant select, delete on public.memory_records to authenticated;
