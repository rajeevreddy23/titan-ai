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

## Security notes (Phase 1)

- JWT signature, audience and expiry are verified on every API request.
- Rate limiting per token or IP (in-process for now; moves to Redis in Phase 4).
- Input validation with Pydantic; slugs, names and emails are constrained in both the
  API and the database.
- Security headers on all web responses; open-redirect protection on `next` parameters.

## Roadmap

1. **Product foundation** (this phase): auth, organizations, roles, invitations, plans, audit, dashboard shell.
2. **AI infrastructure:** model-provider abstraction (Claude primary, Gemini alternative), structured outputs, tool calling, token and cost tracking.
3. **Agent architecture:** agent registry, department templates, custom employee studio, permissions.
4. **Task execution:** Commander planner, task DAGs, Celery on Redis, parallelism, retries, approvals, live activity over SSE, QA verification. First end-to-end demo.
5. **Specialized departments.**
6. **Workflow Studio.**
7. **Knowledge and memory:** uploads, OCR, pgvector, scoped memory.
8. **Mobile and voice:** PWA, speech, camera capture, push.
9. **Integrations:** framework, then GitHub, Google, Slack, Shopify, REST.
10. **Production:** security audit, tests, monitoring, deployment, docs.
