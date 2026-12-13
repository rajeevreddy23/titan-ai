# API reference

The full OpenAPI 3 schema is in [openapi.json](openapi.json) (regenerate with
`cd apps/api && uv run python -c "import json; from app.main import create_app; print(json.dumps(create_app().openapi(), indent=1))" > ../../docs/openapi.json`).
In development, interactive docs are served at `http://localhost:8000/docs`.

All endpoints except `/health`, `/plans` and the OAuth callback require
`Authorization: Bearer <Supabase access token>`. Organization endpoints take the
organization **slug** and apply the caller's role. Errors are JSON `{"detail": "..."}`;
`402` means a plan limit was reached, `403` a missing role, `409` missing server
configuration.

| Area | Endpoints |
| --- | --- |
| Account | `GET/PATCH /me`, `GET /me/organizations` |
| Organizations | `POST /organizations`, `GET/PATCH/DELETE /organizations/{slug}`, members, invitations, `POST /invitations/accept`, audit logs |
| Plans and billing | `GET /plans`, `GET /organizations/{slug}/billing`, `POST …/billing/checkout`, `POST …/billing/portal`, `POST /billing/webhook` (Stripe); super admin: `GET /admin/overview`, `PUT /admin/plans/{id}`, `PUT /admin/organizations/{id}/plan` |
| AI workforce | `GET /agent-templates`, `GET /models`, `GET /tools`, `/organizations/{slug}/agents` (list, create, hire, get, update, duplicate, delete), `POST /workforce/bootstrap` |
| Execution | `/organizations/{slug}/objectives` (create, list, get, cancel, `GET …/events` SSE), `/tasks`, `/projects`, `/approvals` and `POST /approvals/{id}/decision`, `/activity`, `/notifications`, `/files`, `/analytics` |
| Workflows | `GET /workflow-templates`, `/organizations/{slug}/workflows` (CRUD, from-template, duplicate, run) |
| Knowledge | `/organizations/{slug}/knowledge/sources` (list, add text/URL, get, reprocess, delete), `POST …/knowledge/upload`, `GET …/knowledge/search`, `/memory` |
| Integrations | `GET /integrations/providers`, `/organizations/{slug}/integrations` (list, connect, OAuth start, test, disconnect, activity), `GET /integrations/oauth/callback` |
| Push | `GET /push/config`, `POST /push/subscriptions`, `POST /push/unsubscribe`, `POST /push/test` |

## Example: give Commander an objective

```bash
curl -X POST "$API/organizations/acme/objectives" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"prompt": "Research three competitors and write a one-page brief"}'
# then stream progress:
curl -N "$API/organizations/acme/objectives/<id>/events" -H "Authorization: Bearer $TOKEN"
```
