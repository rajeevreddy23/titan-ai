"""Connections: storing and loading credentials, OAuth, token refresh and activity history."""

import base64
import hashlib
import json
import secrets as pysecrets
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import asyncpg
import httpx

from app.config import get_settings
from app.db import Connection
from app.integrations import crypto
from app.integrations.providers import PROVIDERS, IntegrationError, Provider, check

GOOGLE_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - endpoint URL, not a secret


def http_client() -> httpx.AsyncClient:
    """All provider traffic goes through here (tests swap in a mock transport)."""
    return httpx.AsyncClient(timeout=30, follow_redirects=False)


def provider_or_404(slug: str) -> Provider:
    p = PROVIDERS.get(slug)
    if p is None:
        raise IntegrationError(f"Unknown integration {slug}")
    return p


async def record_activity(
    conn: Connection,
    *,
    organization_id: str,
    integration_id: str | None,
    provider: str,
    action: str,
    access: str,
    status: str,
    detail: str = "",
    agent_id: str | None = None,
    task_id: str | None = None,
    user_id: str | None = None,
) -> None:
    await conn.execute(
        """insert into public.integration_activity
             (organization_id, integration_id, provider, action, access, status, detail, agent_id, task_id, user_id)
           values ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8::uuid, $9::uuid, $10::uuid)""",
        organization_id,
        integration_id,
        provider,
        action,
        access,
        status,
        detail[:500],
        agent_id,
        task_id,
        user_id,
    )


async def save_connection(
    conn: Connection,
    *,
    organization_id: str,
    provider: Provider,
    label: str,
    account: str,
    config: dict[str, Any],
    creds: dict[str, Any],
    user_id: str,
    expires_at: datetime | None = None,
) -> str:
    """Insert or replace a connection. Must run with the system role."""
    integration_id = await conn.fetchval(
        """insert into public.integrations (organization_id, provider, label, status, account, config, scopes, connected_by,
                                            last_error)
           values ($1::uuid, $2, $3, 'connected', $4, $5::jsonb, $6, $7::uuid, null)
           on conflict (organization_id, provider, label) do update
             set status = 'connected', account = excluded.account, config = excluded.config, scopes = excluded.scopes,
                 connected_by = excluded.connected_by, last_error = null
           returning id::text""",
        organization_id,
        provider.slug,
        label,
        account,
        json.dumps(config),
        provider.scopes,
        user_id,
    )
    await conn.execute(
        """insert into public.integration_secrets (integration_id, ciphertext, expires_at) values ($1::uuid, $2, $3)
           on conflict (integration_id) do update set ciphertext = excluded.ciphertext, expires_at = excluded.expires_at""",
        integration_id,
        crypto.encrypt(creds),
        expires_at,
    )
    return str(integration_id)


async def verify(provider: Provider, creds: dict[str, Any], config: dict[str, Any]) -> str:
    async with http_client() as client:
        try:
            return await provider.verify(client, creds, config)
        except httpx.HTTPError as exc:
            raise IntegrationError(f"Could not reach {provider.name}: {type(exc).__name__}") from exc


# --- OAuth (Google) --------------------------------------------------------------


def redirect_uri() -> str:
    return get_settings().public_api_url.rstrip("/") + "/integrations/oauth/callback"


async def start_oauth(
    conn: Connection, *, organization_id: str, provider: Provider, label: str, user_id: str
) -> str:
    s = get_settings()
    if not (s.google_client_id and s.google_client_secret):
        raise IntegrationError("Google OAuth is not configured (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET).")
    state = pysecrets.token_urlsafe(32)
    verifier = pysecrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    await conn.execute("delete from public.oauth_states where created_at < now() - interval '1 hour'")
    await conn.execute(
        """insert into public.oauth_states (state, organization_id, provider, label, user_id, code_verifier)
           values ($1, $2::uuid, $3, $4, $5::uuid, $6)""",
        state,
        organization_id,
        provider.slug,
        label,
        user_id,
        verifier,
    )
    params = {
        "client_id": s.google_client_id,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": " ".join(provider.scopes),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{GOOGLE_AUTHORIZE}?{urlencode(params)}"


async def _token_request(data: dict[str, str]) -> dict[str, Any]:
    s = get_settings()
    async with http_client() as client:
        resp = await client.post(
            GOOGLE_TOKEN_URL,
            data=data | {"client_id": s.google_client_id, "client_secret": s.google_client_secret},
        )
    if resp.status_code >= 400:
        try:
            err = resp.json().get("error_description") or resp.json().get("error")
        except ValueError:
            err = resp.text[:200]
        raise IntegrationError(f"Google sign-in failed: {err}")
    return dict(resp.json())


async def finish_oauth(pool: asyncpg.Pool, state: str, code: str) -> tuple[str, str]:
    """Exchange the code, verify the account and store the connection. Returns (org slug, provider)."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """delete from public.oauth_states where state = $1 and created_at > now() - interval '15 minutes'
               returning organization_id::text, provider, label, user_id::text, code_verifier""",
            state,
        )
        if row is None:
            raise IntegrationError("This sign-in link expired. Start the connection again.")
        slug = await conn.fetchval(
            "select slug from public.organizations where id = $1::uuid", row["organization_id"]
        )
    provider = provider_or_404(row["provider"])
    tokens = await _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri(),
            "code_verifier": row["code_verifier"],
        }
    )
    granted = set(str(tokens.get("scope", "")).split())
    missing = [sc for sc in provider.scopes if sc not in granted]
    if missing:
        raise IntegrationError(
            "Google did not grant every permission TITAN asked for. Try again and allow all."
        )
    creds = {"access_token": tokens["access_token"], "refresh_token": tokens.get("refresh_token", "")}
    if not creds["refresh_token"]:
        raise IntegrationError(
            "Google did not return a refresh token. Remove TITAN's access in your Google account and retry."
        )
    expires = datetime.now(UTC) + timedelta(seconds=int(tokens.get("expires_in", 3600)))
    account = await verify(provider, creds, {})
    async with pool.acquire() as conn, conn.transaction():
        integration_id = await save_connection(
            conn,
            organization_id=row["organization_id"],
            provider=provider,
            label=row["label"],
            account=account,
            config={},
            creds=creds,
            user_id=row["user_id"],
            expires_at=expires,
        )
        await record_activity(
            conn,
            organization_id=row["organization_id"],
            integration_id=integration_id,
            provider=provider.slug,
            action="connected",
            access="admin",
            status="success",
            detail=account,
            user_id=row["user_id"],
        )
    return str(slug), provider.slug


# --- Loading a connection for use ------------------------------------------------


async def load(
    pool: asyncpg.Pool, organization_id: str, provider_slug: str, label: str | None = None
) -> tuple[asyncpg.Record, dict[str, Any]]:
    """Return (integration row, decrypted credentials), refreshing OAuth tokens when due."""
    provider = provider_or_404(provider_slug)
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """select i.id::text, i.label, i.status, i.config, i.account, s.ciphertext, s.expires_at
               from public.integrations i join public.integration_secrets s on s.integration_id = i.id
               where i.organization_id = $1::uuid and i.provider = $2 and i.status <> 'disconnected'
                 and ($3::text is null or i.label = $3)
               order by i.updated_at desc""",
            organization_id,
            provider_slug,
            label,
        )
    if not rows:
        hint = f' named "{label}"' if label else ""
        raise IntegrationError(
            f"{provider.name}{hint} is not connected. An admin can connect it under Integrations."
        )
    if len(rows) > 1 and label is None:
        names = ", ".join(r["label"] for r in rows)
        raise IntegrationError(
            f"Several {provider.name} connections exist ({names}); pass connection with one of them."
        )
    row = rows[0]
    try:
        creds = crypto.decrypt(row["ciphertext"])
    except crypto.CredentialError as exc:
        raise IntegrationError(str(exc)) from exc
    if provider.auth == "oauth" and (
        row["expires_at"] is None or row["expires_at"] < datetime.now(UTC) + timedelta(seconds=60)
    ):
        try:
            tokens = await _token_request(
                {"grant_type": "refresh_token", "refresh_token": creds["refresh_token"]}
            )
        except IntegrationError as exc:
            async with pool.acquire() as conn:
                await conn.execute(
                    "update public.integrations set status = 'error', last_error = $2 where id = $1::uuid",
                    row["id"],
                    str(exc),
                )
            raise IntegrationError(f"{provider.name} access expired or was revoked. Reconnect it.") from exc
        creds["access_token"] = tokens["access_token"]
        async with pool.acquire() as conn:
            await conn.execute(
                "update public.integration_secrets set ciphertext = $2, expires_at = $3 where integration_id = $1::uuid",
                row["id"],
                crypto.encrypt(creds),
                datetime.now(UTC) + timedelta(seconds=int(tokens.get("expires_in", 3600))),
            )
    config = row["config"] if isinstance(row["config"], dict) else json.loads(row["config"] or "{}")
    return row, creds | {"_config": config}


__all__ = ["IntegrationError", "check"]
