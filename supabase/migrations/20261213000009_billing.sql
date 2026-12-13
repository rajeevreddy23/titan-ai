-- Stripe billing: each paid plan maps to a Stripe recurring Price; subscriptions
-- remember the Stripe customer; webhook events are recorded once (idempotency).
alter table public.plans add column stripe_price_id text unique;
alter table public.subscriptions add column customer_reference text;
create index subscriptions_customer_idx on public.subscriptions (customer_reference);

create table public.billing_events (
  id text primary key,                 -- Stripe event id
  type text not null,
  organization_id uuid references public.organizations (id) on delete set null,
  received_at timestamptz not null default now()
);
alter table public.billing_events enable row level security;
-- No client grants: only the backend reads or writes billing events.
