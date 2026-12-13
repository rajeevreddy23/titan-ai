-- Phase 8: Web push subscriptions (one row per browser/device a user enabled).
create table public.push_subscriptions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users (id) on delete cascade,
  endpoint text not null unique,
  p256dh text not null,
  auth text not null,
  user_agent text,
  created_at timestamptz not null default now(),
  last_success_at timestamptz,
  constraint push_endpoint_https check (endpoint like 'https://%')
);
create index push_subscriptions_user_idx on public.push_subscriptions (user_id);

alter table public.push_subscriptions enable row level security;

create policy push_select_own on public.push_subscriptions for select to authenticated
  using (user_id = auth.uid());
create policy push_insert_own on public.push_subscriptions for insert to authenticated
  with check (user_id = auth.uid());
create policy push_delete_own on public.push_subscriptions for delete to authenticated
  using (user_id = auth.uid());

grant select, insert, delete on public.push_subscriptions to authenticated;
