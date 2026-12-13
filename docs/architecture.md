# Architecture

## Request flow

```
Browser ──(Supabase Auth: sign in / sign up)──▶ Supabase Auth
   │
   ▼
Next.js (apps/web)
   │  src/proxy.ts refreshes the session cookie and redirects signed-out visitors
   │  Server Components and Server Actions call the API with the user's access token
   ▼
FastAPI (apps/api)
   │  verifies the JWT (project JWKS, or the legacy HS256 secret)
   │  opens a transaction as the `authenticated` role with the user's claims
   ▼
Postgres (Supabase)  ── row-level security decides what that user can read and write
```

The browser never talks to Postgres for organization data. Even so, every table has
row-level security, so the Supabase client and the API share one source of truth for
access, and a bug in an endpoint cannot leak another organization's rows.

## Tenancy and roles

- Every organization-owned row carries `organization_id`. Policies use
  `is_org_member(org)` and `has_org_role(org, min_role)`.
- Roles, highest first: owner, admin, manager, employee, viewer. Super admin is a
  platform flag on `users`, which clients cannot set.
- Owners manage everyone; admins manage roles below admin. An organization always keeps
  at least one owner (enforced by a trigger).
- Organization creation and invitation acceptance go through `SECURITY DEFINER`
  functions (`create_organization`, `accept_invitation`); clients cannot insert
  memberships directly.
- Invitations store only a SHA-256 hash of the token, expire after 7 days, and can only
  be accepted by the invited email address.

## Plans and limits

Plans and their limits are rows in `plans` (`limits` JSON, `-1` = unlimited). Code reads
limits from there; nothing is hardcoded. New organizations start on `free`.

## Audit log

Every change made through the API writes an `audit_logs` row in the same transaction,
with actor, action, target, metadata, IP and user agent. Only admins can read it and
only the backend can write it.

## Execution engine

- Jobs live in a Postgres `jobs` table and are claimed with `FOR UPDATE SKIP LOCKED`
  by the worker (`python -m app.worker`, or embedded in the API). This replaces Celery
  and Redis with one less service to run, with retries and stale-lock recovery.
- An objective is a root task; Commander's plan becomes child tasks plus
  `task_dependencies`. Ready tasks run in parallel, QA verifies, Commander synthesizes.
- Sibling completions lock the root with `FOR NO KEY UPDATE` (a plain `FOR UPDATE`
  deadlocks with the key-share locks taken by log inserts).
- Workflow runs reuse the same tables: the run is a root task and each node is a task,
  so workflows appear in Command Center with the same live log and approvals.

See [security.md](security.md) for the security model.

## Roadmap (all phases shipped)

1. Product foundation: auth, organizations, roles, invitations, plans, audit, dashboard shell.
2. AI infrastructure: provider abstraction (Claude primary, Gemini alternative), tool calling, usage and cost tracking.
3. Agent architecture: registry, department templates, employee studio, permissions.
4. Task execution: Commander planner, task graphs, Postgres job queue, parallelism, retries, approvals, live activity over SSE, QA verification.
5. Specialized departments: 20 prebuilt employees across 8 departments.
6. Workflow Studio.
7. Knowledge and memory: uploads, OCR, pgvector, scoped memory.
8. Mobile and voice: PWA, speech in and out, camera capture, push.
9. Integrations: framework, GitHub, Google Drive, Gmail, Slack, Shopify, Notion, REST.
10. Production: security hardening, Admin Center, tests, deployment and docs.
