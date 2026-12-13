# Deployment

TITAN runs as three pieces: **Supabase** (Postgres with pgvector, Auth, Storage),
**Render** (the FastAPI API and the background worker, from one Docker image) and
**Vercel** (the Next.js web app).

## 1. Supabase

1. Create a project. Note the project URL and the publishable (anon) key.
2. Apply the schema: `supabase link --project-ref <ref>` then `supabase db push`.
   This creates every table, the row-level-security policies, the default plans and
   enables `vector` in the `extensions` schema.
3. **Auth > URL Configuration**: set the Site URL to your web URL and add
   `https://<web-domain>/auth/callback` (and `http://localhost:3000/auth/callback` for development)
   to the redirect URLs.
4. **Storage**: create a **private** bucket named `titan-files`.
5. **Database > Connection string**: copy the pooler URI (session mode) for `DATABASE_URL`.
6. Make yourself platform super admin after you sign up once:
   `update public.users set is_super_admin = true where email = '<you>';` (SQL editor).

## 2. Render (API and worker)

1. New > Blueprint, pick this repository. Render reads `render.yaml` and creates
   `titan-api` (web service, health check `/health`) and `titan-worker` (background worker).
2. Fill in the secrets it asks for:

| Variable | Required | Notes |
| --- | --- | --- |
| `DATABASE_URL` | yes | Supabase pooler URI |
| `SUPABASE_URL` | yes | `https://<ref>.supabase.co` (JWTs are verified against its JWKS) |
| `PUBLIC_WEB_URL` | yes | Your Vercel URL; used in links and redirects |
| `PUBLIC_API_URL` | yes | The `titan-api` URL; OAuth callbacks go to `<PUBLIC_API_URL>/integrations/oauth/callback` |
| `CORS_ORIGINS` | yes | JSON list, e.g. `["https://titan.example.com"]` |
| `ANTHROPIC_API_KEY` | for real AI | Without it (and without Gemini) tasks run on the labelled demo model |
| `GEMINI_API_KEY` | optional | Gemini models and semantic knowledge search |
| `SUPABASE_SERVICE_ROLE_KEY` | yes with `STORAGE_BACKEND=supabase` | Server only. Never put it in the web app |
| `ENCRYPTION_KEY` | for integrations | Fernet key. Changing it makes stored credentials unreadable (reconnect them) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | optional | Google Drive and Gmail. OAuth client type "Web application" with the callback above as an authorized redirect URI |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` / `VAPID_SUBJECT` | optional | Web push |
| `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` | optional | Online payments (see below) |

Generate keys with the commands in `apps/api/.env.example`.

**Single service option:** to avoid paying for a separate worker, delete the worker from
the Blueprint and set `RUN_EMBEDDED_WORKER=true` on `titan-api`. Keep exactly one place
running the worker loop per deployment if you want predictable scheduling, although the
queue is safe with several (jobs are claimed with `FOR UPDATE SKIP LOCKED`).

With `ENVIRONMENT=production` the API refuses to start without `SUPABASE_URL` and a real
`PUBLIC_WEB_URL`, adds HSTS, and hides `/docs` (the schema is in [openapi.json](openapi.json)).

## 3. Vercel (web)

1. Import the repository, set **Root Directory** to `apps/web` (framework: Next.js).
2. Environment variables:

| Variable | Value |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Supabase publishable (anon) key |
| `TITAN_API_URL` | The `titan-api` URL (called only from the server) |

3. Deploy, then put the Vercel URL into `PUBLIC_WEB_URL` and `CORS_ORIGINS` on Render
   and into Supabase Auth's URL configuration.

## 4. Stripe (online payments, optional)

1. In Stripe, create a Product for each paid plan (Pro, Business) with a **recurring monthly Price**.
2. Developers > Webhooks: add the endpoint `<PUBLIC_API_URL>/billing/webhook` with the events
   `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`
   and `customer.subscription.deleted`. Copy its signing secret.
3. Set `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` on Render.
4. Settings > Billing > Customer portal: enable it, and allow plan switching between your plan prices.
5. In TITAN's Admin Center, paste each plan's Stripe price id (`price_…`).

Owners and admins then see "Upgrade" buttons on the Billing page. Checkout and the portal
are hosted by Stripe, so card data never touches TITAN. The plan changes only when Stripe's
signed webhook arrives; events are processed once, and a cancelled subscription returns the
organization to the Free plan.

## 5. After the first deploy

- Sign up, create an organization, open Command Center and run an objective.
- Admin Center (super admins): adjust plans and limits; they apply immediately.
- Integrations: connect tools, then enable the matching tools and permissions on each AI employee.
- Notifications: turn on push for your devices.

## Operations

- **Health:** `GET /health` checks the database.
- **Logs:** the worker logs each job; failures are retried (`JOB_MAX_ATTEMPTS`, default 3) and
  then marked failed with the error shown in Command Center.
- **Migrations:** add a new file in `supabase/migrations` and run `supabase db push`.
- **Backups:** use Supabase's daily backups or point-in-time recovery.
