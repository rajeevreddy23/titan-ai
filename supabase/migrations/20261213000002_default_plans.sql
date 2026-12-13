-- Default subscription plans (needed in every environment: new organizations start on 'free').
insert into public.plans (id, name, description, price_monthly_cents, limits, features, sort_order) values
  ('free', 'Free', 'Explore TITAN with a small AI team.', 0,
   '{"members": 3, "ai_employees": 3, "workflows": 2, "monthly_tasks": 100, "monthly_tokens": 500000, "knowledge_storage_mb": 100}',
   '["Command Center", "Prebuilt AI employees", "Community support"]', 10),
  ('pro', 'Pro', 'More employees, workflows and usage for professionals.', 2900,
   '{"members": 5, "ai_employees": 15, "workflows": 25, "monthly_tasks": 2000, "monthly_tokens": 10000000, "knowledge_storage_mb": 5000}',
   '["Custom employee builder", "Workflow Studio", "Knowledge Center", "Email support"]', 20),
  ('business', 'Business', 'Shared workspaces, team management and advanced analytics.', 9900,
   '{"members": 50, "ai_employees": 100, "workflows": 250, "monthly_tasks": 20000, "monthly_tokens": 100000000, "knowledge_storage_mb": 50000}',
   '["Team management", "Advanced analytics", "Integrations", "Priority support"]', 30),
  ('enterprise', 'Enterprise', 'Custom limits, advanced access control and enterprise integrations.', null,
   '{"members": -1, "ai_employees": -1, "workflows": -1, "monthly_tasks": -1, "monthly_tokens": -1, "knowledge_storage_mb": -1}',
   '["Custom limits", "SSO and advanced access control", "Enterprise integrations", "Dedicated support"]', 40)
on conflict (id) do update set
  name = excluded.name,
  description = excluded.description,
  price_monthly_cents = excluded.price_monthly_cents,
  limits = excluded.limits,
  features = excluded.features,
  sort_order = excluded.sort_order;
