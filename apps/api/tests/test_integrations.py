"""Integrations: encrypted credentials, role checks, real verification (mocked transport),
agent tools with activity history, Google OAuth with PKCE and token refresh, SSRF guard, plan limit."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.fernet import Fernet

from app.config import get_settings
from app.db import get_pool
from app.integrations import service
from app.integrations.tools import github_list_issues, gmail_send, slack_post_message
from app.tools.base import ToolContext, ToolError
from app.tools.builtin import effective_access
from app.tools.registry import get_tool
from tests.test_api import invite_and_join
from tests.test_engine import setup_org
from tests.test_knowledge import org_id

TOKEN = "github_pat_SECRET_VALUE_123"


class Fake:
    """Routes provider HTTP calls to handlers keyed by (method, host+path)."""

    def __init__(self):
        self.routes = {}
        self.calls: list[httpx.Request] = []

    def on(self, method, url, status=200, body=None):
        self.routes[(method, url)] = (status, body if body is not None else {})

    def client(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.calls.append(request)
            key = (request.method, f"{request.url.host}{request.url.path}")
            if key not in self.routes:
                return httpx.Response(404, json={"message": "no route"})
            status, body = self.routes[key]
            return httpx.Response(status, json=body)

        return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(service, "http_client", f.client)
    return f


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setattr(get_settings(), "encryption_key", Fernet.generate_key().decode())


async def ctx_for(client, owner, slug):
    oid = await org_id(slug)
    resp = await client.post(
        f"/organizations/{slug}/objectives",
        json={"prompt": "Integration test objective"},
        headers=owner.headers,
    )
    task_id = resp.json()["id"]
    return ToolContext(
        pool=get_pool(),
        organization_id=oid,
        task_id=task_id,
        root_task_id=task_id,
        project_id=None,
        agent_id=None,
        agent_name="Tester",
    )


async def test_requires_encryption_key_and_admin(client, make_user, fake):
    owner, slug = await setup_org(client, make_user)
    resp = await client.post(
        f"/organizations/{slug}/integrations/github", json={"values": {"token": TOKEN}}, headers=owner.headers
    )
    assert resp.status_code == 409
    listing = (await client.get(f"/organizations/{slug}/integrations", headers=owner.headers)).json()
    assert listing["encryption_ready"] is False and listing["can_manage"] is True
    assert {p["slug"] for p in listing["providers"]} == {
        "github",
        "slack",
        "notion",
        "shopify",
        "google_drive",
        "gmail",
        "rest",
    }


async def test_connect_github_and_use_tool(client, make_user, fake, keyed):
    owner, slug = await setup_org(client, make_user)
    member = await make_user()
    await invite_and_join(client, owner, slug, member, role="manager")
    base = f"/organizations/{slug}/integrations"

    # A manager cannot connect; only admins and owners.
    resp = await client.post(f"{base}/github", json={"values": {"token": TOKEN}}, headers=member.headers)
    assert resp.status_code == 403

    # Rejected credentials surface the provider's answer and are logged as failed.
    fake.on("GET", "api.github.com/user", 401, {"message": "Bad credentials"})
    resp = await client.post(f"{base}/github", json={"values": {"token": "bad"}}, headers=owner.headers)
    assert resp.status_code == 400 and "rejected the credentials" in resp.json()["detail"]

    fake.on("GET", "api.github.com/user", 200, {"login": "octo"})
    resp = await client.post(f"{base}/github", json={"values": {"token": TOKEN}}, headers=owner.headers)
    assert resp.status_code == 201, resp.text
    conn_row = resp.json()
    assert conn_row["account"] == "octo" and conn_row["status"] == "connected"
    assert TOKEN not in json.dumps(conn_row)
    assert fake.calls[-1].headers["Authorization"] == f"Bearer {TOKEN}"

    async with get_pool().acquire() as conn:
        secret = await conn.fetchval("select ciphertext from public.integration_secrets")
        assert TOKEN not in secret
        assert not await conn.fetchval(
            "select has_table_privilege('authenticated', 'public.integration_secrets', 'select')"
        )

    # Members can see the connection and its history (but never the token).
    listing = (await client.get(base, headers=member.headers)).json()
    assert listing["can_manage"] is False and listing["connections"][0]["account"] == "octo"

    ctx = await ctx_for(client, owner, slug)
    fake.on(
        "GET",
        "api.github.com/repos/acme/app/issues",
        200,
        [
            {
                "number": 7,
                "title": "Bug",
                "state": "open",
                "user": {"login": "a"},
                "labels": [],
                "html_url": "u",
            }
        ],
    )
    out = await github_list_issues(ctx, {"repo": "acme/app"})
    assert '"number": 7' in out
    with pytest.raises(ToolError):
        await github_list_issues(ctx, {"repo": "not-a-repo"})

    # Slack is not connected: the tool says so instead of pretending.
    with pytest.raises(ToolError, match="not connected"):
        await slack_post_message(ctx, {"channel": "general", "text": "hi"})

    history = (await client.get(f"{base}/activity", headers=member.headers)).json()
    assert isinstance(history, list), history
    actions = [(h["provider"], h["action"], h["status"]) for h in history]
    assert ("github", "List issues", "success") in actions
    assert ("github", "connect", "failed") in actions
    assert ("slack", "Post message", "failed") in actions

    # Test, then disconnect removes the stored secret.
    test = (await client.post(f"{base}/connections/{conn_row['id']}/test", headers=owner.headers)).json()
    assert test == {"ok": True, "detail": "octo"}
    assert (
        await client.delete(f"{base}/connections/{conn_row['id']}", headers=owner.headers)
    ).status_code == 204
    async with get_pool().acquire() as conn:
        assert (
            await conn.fetchval(
                "select count(*) from public.integration_secrets s join public.integrations i "
                "on i.id = s.integration_id where i.organization_id = $1::uuid",
                ctx.organization_id,
            )
            == 0
        )


async def test_slack_error_and_risk_levels(client, make_user, fake, keyed):
    owner, slug = await setup_org(client, make_user)
    fake.on("POST", "slack.com/api/auth.test", 200, {"ok": True, "team": "Acme", "user": "titan"})
    resp = await client.post(
        f"/organizations/{slug}/integrations/slack",
        json={"values": {"token": "xoxb-1"}},
        headers=owner.headers,
    )
    assert resp.json()["account"] == "Acme (titan)"
    ctx = await ctx_for(client, owner, slug)
    fake.on("POST", "slack.com/api/chat.postMessage", 200, {"ok": False, "error": "channel_not_found"})
    with pytest.raises(ToolError, match="channel_not_found"):
        await slack_post_message(ctx, {"channel": "nope", "text": "hi"})

    assert get_tool("gmail_send").access == "high_impact"
    assert get_tool("slack_post_message").access == "external"
    rest = get_tool("rest_api_request")
    assert effective_access(rest, {"method": "GET", "path": "/x"}) == "read"
    assert effective_access(rest, {"method": "POST", "path": "/x"}) == "high_impact"


async def test_rest_blocks_private_hosts_and_plan_limit(client, make_user, fake, keyed):
    owner, slug = await setup_org(client, make_user)
    base = f"/organizations/{slug}/integrations"
    resp = await client.post(
        f"{base}/rest",
        json={"label": "Internal", "values": {"base_url": "http://127.0.0.1:8000"}},
        headers=owner.headers,
    )
    assert resp.status_code == 400 and "private" in resp.json()["detail"]
    # Shopify domains are validated before any request is made.
    resp = await client.post(
        f"{base}/shopify",
        json={"values": {"shop": "evil.example.com", "token": "shpat_x"}},
        headers=owner.headers,
    )
    assert resp.status_code == 400 and "myshopify.com" in resp.json()["detail"]

    fake.on("GET", "api.github.com/user", 200, {"login": "octo"})
    fake.on("POST", "slack.com/api/auth.test", 200, {"ok": True, "team": "A", "user": "b"})
    fake.on("GET", "api.notion.com/v1/users/me", 200, {"bot": {"workspace_name": "W"}})
    assert (
        await client.post(f"{base}/github", json={"values": {"token": "t"}}, headers=owner.headers)
    ).status_code == 201
    assert (
        await client.post(f"{base}/slack", json={"values": {"token": "t"}}, headers=owner.headers)
    ).status_code == 201
    # Free plan allows 2; reconnecting an existing one is still fine.
    assert (
        await client.post(f"{base}/notion", json={"values": {"token": "t"}}, headers=owner.headers)
    ).status_code == 402
    assert (
        await client.post(f"{base}/github", json={"values": {"token": "t2"}}, headers=owner.headers)
    ).status_code == 201


async def test_google_oauth_pkce_and_refresh(client, make_user, fake, keyed, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", "cid")
    monkeypatch.setattr(s, "google_client_secret", "csecret")
    owner, slug = await setup_org(client, make_user)
    resp = await client.post(
        f"/organizations/{slug}/integrations/gmail/oauth/start", json={}, headers=owner.headers
    )
    url = urlparse(resp.json()["url"])
    q = parse_qs(url.query)
    assert url.netloc == "accounts.google.com" and q["code_challenge_method"] == ["S256"]
    assert q["redirect_uri"] == ["http://localhost:8000/integrations/oauth/callback"]
    assert "https://www.googleapis.com/auth/gmail.send" in q["scope"][0]

    scopes = "https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send"
    fake.on(
        "POST",
        "oauth2.googleapis.com/token",
        200,
        {"access_token": "at1", "refresh_token": "rt1", "expires_in": 3600, "scope": scopes},
    )
    fake.on("GET", "gmail.googleapis.com/gmail/v1/users/me/profile", 200, {"emailAddress": "ops@acme.test"})
    resp = await client.get(
        f"/integrations/oauth/callback?state={q['state'][0]}&code=abc", follow_redirects=False
    )
    assert resp.status_code == 303
    assert resp.headers["location"].endswith(f"/o/{slug}/integrations?connected=gmail")
    token_call = next(c for c in fake.calls if c.url.host == "oauth2.googleapis.com")
    assert b"code_verifier=" in token_call.content
    # The state is single-use.
    again = await client.get(
        f"/integrations/oauth/callback?state={q['state'][0]}&code=abc", follow_redirects=False
    )
    assert "integration_error" in again.headers["location"]

    # Expired access token is refreshed before sending.
    async with get_pool().acquire() as conn:
        await conn.execute(
            "update public.integration_secrets set expires_at = $1", datetime.now(UTC) - timedelta(minutes=5)
        )
    fake.on("POST", "oauth2.googleapis.com/token", 200, {"access_token": "at2", "expires_in": 3600})
    fake.on("POST", "gmail.googleapis.com/gmail/v1/users/me/messages/send", 200, {"id": "m1"})
    ctx = await ctx_for(client, owner, slug)
    out = await gmail_send(ctx, {"to": "client@example.com", "subject": "Hi", "body": "Hello"})
    assert '"id": "m1"' in out
    assert fake.calls[-1].headers["Authorization"] == "Bearer at2"
    with pytest.raises(ToolError):
        await gmail_send(ctx, {"to": "a@b.c\r\nBcc: x@y.z", "subject": "s", "body": "b"})
