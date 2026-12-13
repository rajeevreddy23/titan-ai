# Security model

This document describes how TITAN protects tenants, credentials and the outside world
from mistakes by users, by AI employees and by the code itself.

## Identity and sessions

- Supabase Auth handles sign-up, sign-in and password resets. The web app keeps the
  session in HTTP-only cookies refreshed by `src/proxy.ts`; signed-out visitors are
  redirected, and `next` redirect parameters are checked against open redirects.
- The API verifies every JWT (signature against the project JWKS, or the legacy HS256
  secret; audience; expiry) before doing anything.

## Tenant isolation

- Every organization-owned row carries `organization_id`, and **every table has
  row-level security**. The API runs each request inside a transaction as the
  Postgres `authenticated` role with the caller's claims, so the database enforces
  access even if an endpoint has a bug.
- Writes that clients must never make (audit entries, usage records, job rows,
  integration secrets) run under a short, explicit `system_role` block in the API.
- Roles: owner > admin > manager > employee > viewer, plus the platform-level super
  admin flag that clients cannot set. Organizations always keep at least one owner.
- Personal knowledge (`user` scope) is visible only to its owner, even to admins.

## AI employees

- **Read-only by default.** Tools are classified `read`, `write`, `external` or
  `high_impact`. Anything above read needs an explicit permission on the employee.
- **High-impact actions always need a human.** Sending email, non-GET API calls and
  similar actions pause the task and create an approval request showing exactly what
  the employee wants to do. Managers and above decide; the decision is audited.
- Network tools refuse private, loopback, link-local and reserved addresses and do not
  follow redirects (SSRF protection). Uploaded and fetched content is treated as data.
- Plan limits cap tokens, tasks, employees, workflows, storage and integrations;
  costs are always shown as estimates.
- No invented progress: statuses come from real execution records, and failures are
  shown with their error.

## Credentials and integrations

- Integration credentials are encrypted with Fernet (`ENCRYPTION_KEY`) and stored in
  `integration_secrets`, a table with **no grants** to client roles. Tokens are never
  returned by any endpoint. Connecting is refused while no key is configured.
- Each connection is verified against the real service before it is saved; failures
  are shown as they are.
- Google uses OAuth 2.0 with PKCE and single-use, 15-minute `state` values; access
  tokens are refreshed automatically and revocation is detected.
- Every integration call (by a person or an AI employee) is written to the activity
  history with its real outcome.
- Only admins and owners can connect or disconnect integrations.

## Payments

- Checkout and the customer portal are hosted by Stripe; card data never reaches TITAN.
- Plans change only from Stripe webhooks whose `Stripe-Signature` (HMAC-SHA256, 5-minute
  tolerance) verifies. Each event id is processed once (`billing_events`).
- Only owners and admins can start checkout or open the portal.

## Web application

- Security headers: `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy`, and a `Permissions-Policy` that allows only same-origin camera and
  microphone. The service worker is served with `no-store` and a strict CSP.
- The browser never receives API tokens for other services. The only browser-facing
  API route is a GET-only allowlist proxy for live event streams and downloads.
- Server Actions carry Next.js' built-in origin checks.

## API

- Pydantic validation on every input, with database constraints as a second layer.
- Rate limiting per token or IP (per instance), security headers, `Cache-Control: no-store`,
  HSTS in production, and interactive docs disabled in production.
- In production the API refuses to start with missing critical configuration.
- The container runs as an unprivileged user.

## Audit

Organization changes, approvals, integration connections and plan changes are written
to `audit_logs` in the same transaction as the change, with actor, IP and user agent.
Admins can read their organization's log.

## Reporting a vulnerability

Please email the maintainers privately rather than opening a public issue.

## Operator checklist

- [ ] `ENVIRONMENT=production` on Render
- [ ] Strong, unique `ENCRYPTION_KEY`, stored only in Render
- [ ] `SUPABASE_SERVICE_ROLE_KEY` only on Render, never in Vercel
- [ ] Storage bucket `titan-files` is private
- [ ] `CORS_ORIGINS` lists only your web origin
- [ ] Supabase Auth redirect URLs list only your domains
- [ ] Email confirmation enabled in Supabase Auth
