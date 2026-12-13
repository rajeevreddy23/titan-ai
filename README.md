# TITAN AI

**One platform. Unlimited AI employees. Intelligent workflows.**

TITAN AI is a multi-agent digital workforce platform. Organizations hire specialized AI
employees, give TITAN Commander an objective in plain language, and supervise the plan,
the parallel execution, the approvals and the verified deliverables.

## What is in the box

| Area | Highlights |
| --- | --- |
| **Command Center** | Objectives by text or voice. Commander plans a task graph, assigns employees, runs independent work in parallel, has QA verify it, and writes the final deliverable. Live log over SSE with real statuses only. |
| **AI workforce** | 20 prebuilt employees across 8 departments, a marketplace, and an employee studio (model, instructions, tools, permissions, knowledge scopes). |
| **Safety** | Agents are read-only by default. Write, external and high-impact tools need an explicit permission, and high-impact actions always wait for human approval. |
| **Workflow Studio** | Visual editor (React Flow) with agent, research, data, document, condition, approval, API, notification and output nodes; templates; manual and cron schedules. |
| **Knowledge Center** | PDF, Word, Excel, CSV, HTML, text, web pages and photos (OCR). pgvector semantic search with Gemini embeddings, keyword search otherwise. Organization, project, employee and personal scopes, plus agent memory. |
| **Integrations** | GitHub, Slack, Notion, Shopify, Google Drive, Gmail (OAuth) and any REST API. Credentials are encrypted, every call is logged with its real result. |
| **Mobile** | Installable PWA, web push notifications, offline page, voice input and read-aloud, camera capture. |
| **Business** | Roles (owner, admin, manager, employee, viewer, plus platform super admin), configurable plans and limits with Stripe subscriptions (Checkout, customer portal, webhooks), usage analytics with estimated costs, audit log, Admin Center. |

Models: Claude (`claude-opus-5-5` by default) is primary, Gemini is the alternative.
Without API keys everything runs on a clearly labelled offline demo model.

## Repository

| Path | What |
| --- | --- |
| `apps/web` | Next.js 16, React 19, TypeScript, Tailwind CSS 4 (deploys to Vercel) |
| `apps/api` | FastAPI on Python 3.12 with uv and asyncpg; also the background worker (deploys to Render) |
| `supabase/migrations` | Postgres schema, row-level security, default plans |
| `docs/` | [Architecture](docs/architecture.md), [security](docs/security.md), [deployment](docs/deployment.md), [API](docs/api.md), screenshots |
| `render.yaml` | Render Blueprint for the API and worker |

## Local development

Prerequisites: Node 22 with pnpm, Python 3.12 with [uv](https://docs.astral.sh/uv/),
and the [Supabase CLI](https://supabase.com/docs/guides/cli) (uses Docker).

```bash
# 1. Database and auth
supabase start           # prints the API URL, publishable key and DB URL
supabase db reset        # applies supabase/migrations

# 2. API (and the worker inside it)
cd apps/api
cp .env.example .env     # DATABASE_URL and SUPABASE_URL from `supabase start`; RUN_EMBEDDED_WORKER=true
uv sync
uv run uvicorn app.main:app --reload --port 8000

# 3. Web
cd apps/web
cp .env.example .env.local
pnpm install
pnpm dev                 # http://localhost:3000
```

Add `ANTHROPIC_API_KEY` (and optionally `GEMINI_API_KEY`) to `apps/api/.env` to use real models.

## Deploying

See [docs/deployment.md](docs/deployment.md): Supabase for Postgres, auth and storage;
Render for the API and worker (`render.yaml`); Vercel for the web app. Secrets are only
ever set in those dashboards, never committed.

## Tests

```bash
cd apps/api && uv run pytest && uv run ruff check . && uv run mypy app   # needs Postgres with pgvector
cd apps/web && pnpm lint && pnpm typecheck && pnpm build
```

CI runs both on every pull request.
