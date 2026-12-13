# TITAN AI

**One platform. Unlimited AI employees. Intelligent workflows.**

TITAN AI is a multi-agent digital workforce platform: organizations create specialized
AI employees, give TITAN Commander an objective in plain language, and supervise the
plan, the parallel execution, the approvals and the verified deliverables.

> Status: **Phase 1, product foundation.** Sign-up, organizations, roles, invitations,
> plans, audit logs and the dashboard shell. See the [build plan](docs/architecture.md#roadmap).

## Repository

| Path | What |
| --- | --- |
| `apps/web` | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Motion |
| `apps/api` | FastAPI on Python 3.12 (uv), asyncpg |
| `supabase/migrations` | Postgres schema, row-level security, default plans |
| `docs/` | Architecture, security model, screenshots |

## Local development

Prerequisites: Node 22 with pnpm, Python 3.12 with [uv](https://docs.astral.sh/uv/),
and the [Supabase CLI](https://supabase.com/docs/guides/cli) (uses Docker).

```bash
# 1. Database and auth
supabase init            # once; keeps the existing supabase/migrations
supabase start           # prints the API URL, publishable key and DB URL
supabase db reset        # applies supabase/migrations

# 2. API
cd apps/api
cp .env.example .env     # DATABASE_URL and SUPABASE_URL from `supabase start`
uv sync
uv run uvicorn app.main:app --reload --port 8000

# 3. Web
cd apps/web
cp .env.example .env.local
pnpm install
pnpm dev                 # http://localhost:3000
```

## Deploying

- **Database and auth:** create a Supabase project, then `supabase link` and `supabase db push`.
  Add `http://localhost:3000/auth/callback` and your production `/auth/callback` URL to
  Auth > URL Configuration.
- **API:** Render web service from `apps/api/Dockerfile`, with `DATABASE_URL`, `SUPABASE_URL`,
  `CORS_ORIGINS` and `PUBLIC_WEB_URL`.
- **Web:** Vercel project with root directory `apps/web`, and the variables in `apps/web/.env.example`.

Secrets are only ever set in those dashboards, never committed.

## Tests

```bash
cd apps/api && uv run pytest     # needs a local Postgres; see apps/api/README.md
cd apps/web && pnpm lint && pnpm typecheck && pnpm build
```
