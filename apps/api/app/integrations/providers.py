"""Provider catalog. Each provider declares how it authenticates, which fields a user
supplies, how a connection is verified against the real service, and the agent
actions it offers with their risk level."""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from app.config import get_settings

Access = Literal["read", "write", "external", "high_impact"]


class IntegrationError(Exception):
    """A provider call failed; the message is safe to show to users and models."""


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    secret: bool = False
    placeholder: str = ""
    help: str = ""
    required: bool = True


@dataclass(frozen=True)
class ActionSpec:
    tool: str
    label: str
    access: Access


Verify = Callable[[httpx.AsyncClient, dict[str, Any], dict[str, Any]], Awaitable[str]]


@dataclass(frozen=True)
class Provider:
    slug: str
    name: str
    category: str
    description: str
    auth: Literal["token", "oauth"]
    docs_url: str
    actions: list[ActionSpec]
    verify: Verify
    fields: list[FieldSpec] = field(default_factory=list)
    scopes: list[str] = field(default_factory=list)
    multiple: bool = False  # several connections per organization (distinguished by label)

    def headers(self, creds: dict[str, Any], config: dict[str, Any]) -> dict[str, str]:
        h = {"User-Agent": "TITAN-AI/1.0", "Accept": "application/json"}
        if self.slug == "github":
            h |= {
                "Authorization": f"Bearer {creds['token']}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        elif self.slug == "slack":
            h["Authorization"] = f"Bearer {creds['token']}"
        elif self.slug == "notion":
            h |= {"Authorization": f"Bearer {creds['token']}", "Notion-Version": "2022-06-28"}
        elif self.slug == "shopify":
            h["X-Shopify-Access-Token"] = creds["token"]
        elif self.auth == "oauth":
            h["Authorization"] = f"Bearer {creds['access_token']}"
        elif self.slug == "rest" and creds.get("header_value"):
            h[config.get("header_name") or "Authorization"] = creds["header_value"]
        return h

    def public(self) -> dict[str, Any]:
        s = get_settings()
        available = True
        unavailable_reason = None
        if self.auth == "oauth" and not (s.google_client_id and s.google_client_secret):
            available = False
            unavailable_reason = "Needs GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET on the server."
        return {
            "slug": self.slug,
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "auth": self.auth,
            "docs_url": self.docs_url,
            "multiple": self.multiple,
            "available": available,
            "unavailable_reason": unavailable_reason,
            "fields": [f.__dict__ for f in self.fields],
            "actions": [a.__dict__ for a in self.actions],
        }


def check(resp: httpx.Response, service: str) -> httpx.Response:
    """Raise a readable error for any non-2xx response (and Slack's ok=false)."""
    if resp.status_code in (401, 403):
        raise IntegrationError(
            f"{service} rejected the credentials ({resp.status_code}). Reconnect the integration."
        )
    if resp.status_code == 404:
        raise IntegrationError(f"{service} returned 404: not found or no access.")
    if resp.status_code == 429:
        raise IntegrationError(f"{service} rate limit reached. Try again later.")
    if resp.status_code >= 400:
        detail = ""
        try:
            body = resp.json()
            detail = str(body.get("message") or body.get("error") or body.get("errors") or "")[:300]
        except ValueError:
            detail = resp.text[:300]
        raise IntegrationError(f"{service} error {resp.status_code}: {detail}".rstrip(": "))
    if service == "Slack":
        body = resp.json()
        if not body.get("ok"):
            raise IntegrationError(f"Slack error: {body.get('error', 'unknown')}")
    return resp


SHOP_DOMAIN = re.compile(r"^[a-z0-9][a-z0-9-]*\.myshopify\.com$")


def shopify_url(config: dict[str, Any]) -> str:
    shop = str(config.get("shop", "")).lower()
    if not SHOP_DOMAIN.match(shop):
        raise IntegrationError("Shop domain must look like your-store.myshopify.com")
    return f"https://{shop}/admin/api/{get_settings().shopify_api_version}/graphql.json"


async def _verify_github(c: httpx.AsyncClient, creds: dict[str, Any], config: dict[str, Any]) -> str:
    r = check(
        await c.get("https://api.github.com/user", headers=PROVIDERS["github"].headers(creds, config)),
        "GitHub",
    )
    return str(r.json().get("login"))


async def _verify_slack(c: httpx.AsyncClient, creds: dict[str, Any], config: dict[str, Any]) -> str:
    r = check(
        await c.post("https://slack.com/api/auth.test", headers=PROVIDERS["slack"].headers(creds, config)),
        "Slack",
    )
    body = r.json()
    return f"{body.get('team')} ({body.get('user')})"


async def _verify_notion(c: httpx.AsyncClient, creds: dict[str, Any], config: dict[str, Any]) -> str:
    r = check(
        await c.get("https://api.notion.com/v1/users/me", headers=PROVIDERS["notion"].headers(creds, config)),
        "Notion",
    )
    body = r.json()
    return str(body.get("bot", {}).get("workspace_name") or body.get("name") or "Notion workspace")


async def _verify_shopify(c: httpx.AsyncClient, creds: dict[str, Any], config: dict[str, Any]) -> str:
    r = check(
        await c.post(
            shopify_url(config),
            headers=PROVIDERS["shopify"].headers(creds, config),
            json={"query": "{ shop { name myshopifyDomain } }"},
        ),
        "Shopify",
    )
    body = r.json()
    if body.get("errors"):
        raise IntegrationError(f"Shopify error: {str(body['errors'])[:300]}")
    return str(body["data"]["shop"]["name"])


async def _verify_drive(c: httpx.AsyncClient, creds: dict[str, Any], config: dict[str, Any]) -> str:
    r = check(
        await c.get(
            "https://www.googleapis.com/drive/v3/about",
            params={"fields": "user(emailAddress)"},
            headers=PROVIDERS["google_drive"].headers(creds, config),
        ),
        "Google Drive",
    )
    return str(r.json()["user"]["emailAddress"])


async def _verify_gmail(c: httpx.AsyncClient, creds: dict[str, Any], config: dict[str, Any]) -> str:
    r = check(
        await c.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers=PROVIDERS["gmail"].headers(creds, config),
        ),
        "Gmail",
    )
    return str(r.json()["emailAddress"])


async def _verify_rest(c: httpx.AsyncClient, creds: dict[str, Any], config: dict[str, Any]) -> str:
    from app.tools.base import ToolError
    from app.tools.builtin import _public_host

    base = str(config.get("base_url", ""))
    try:
        _public_host(base)
    except ToolError as exc:
        raise IntegrationError(str(exc)) from exc
    path = str(config.get("health_path") or "")
    if path:
        check(
            await c.get(
                base.rstrip("/") + "/" + path.lstrip("/"), headers=PROVIDERS["rest"].headers(creds, config)
            ),
            "API",
        )
    return base


PROVIDERS: dict[str, Provider] = {
    p.slug: p
    for p in [
        Provider(
            slug="github",
            name="GitHub",
            category="Engineering",
            description="Read repositories and issues, and open issues for your team.",
            auth="token",
            docs_url="https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens",
            fields=[
                FieldSpec(
                    "token",
                    "Personal access token",
                    secret=True,
                    placeholder="github_pat_…",
                    help="Fine-grained token with access to the repositories TITAN may use.",
                )
            ],
            actions=[
                ActionSpec("github_list_issues", "List issues", "read"),
                ActionSpec("github_read_file", "Read a file", "read"),
                ActionSpec("github_create_issue", "Create an issue", "external"),
            ],
            verify=_verify_github,
        ),
        Provider(
            slug="slack",
            name="Slack",
            category="Communication",
            description="Read channel lists and post messages as your Slack app.",
            auth="token",
            docs_url="https://api.slack.com/authentication/token-types#bot",
            fields=[
                FieldSpec(
                    "token",
                    "Bot token",
                    secret=True,
                    placeholder="xoxb-…",
                    help="From your Slack app's OAuth & Permissions page (scopes: channels:read, chat:write).",
                )
            ],
            actions=[
                ActionSpec("slack_list_channels", "List channels", "read"),
                ActionSpec("slack_post_message", "Post a message", "external"),
            ],
            verify=_verify_slack,
        ),
        Provider(
            slug="notion",
            name="Notion",
            category="Knowledge",
            description="Search pages shared with your integration and create new pages.",
            auth="token",
            docs_url="https://developers.notion.com/docs/create-a-notion-integration",
            fields=[
                FieldSpec(
                    "token",
                    "Internal integration secret",
                    secret=True,
                    placeholder="ntn_…",
                    help="Share the pages TITAN may use with the integration in Notion.",
                )
            ],
            actions=[
                ActionSpec("notion_search", "Search pages", "read"),
                ActionSpec("notion_create_page", "Create a page", "write"),
            ],
            verify=_verify_notion,
        ),
        Provider(
            slug="shopify",
            name="Shopify",
            category="Commerce",
            description="Read orders and products from your store.",
            auth="token",
            docs_url="https://help.shopify.com/en/manual/apps/app-types/custom-apps",
            fields=[
                FieldSpec("shop", "Shop domain", placeholder="your-store.myshopify.com"),
                FieldSpec(
                    "token",
                    "Admin API access token",
                    secret=True,
                    placeholder="shpat_…",
                    help="From a custom app with read_orders and read_products scopes.",
                ),
            ],
            actions=[
                ActionSpec("shopify_list_orders", "List orders", "read"),
                ActionSpec("shopify_list_products", "List products", "read"),
            ],
            verify=_verify_shopify,
        ),
        Provider(
            slug="google_drive",
            name="Google Drive",
            category="Knowledge",
            description="Search and read files in Google Drive (read-only).",
            auth="oauth",
            docs_url="https://developers.google.com/drive/api/guides/about-auth",
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
            actions=[
                ActionSpec("drive_search", "Search files", "read"),
                ActionSpec("drive_read_file", "Read a file", "read"),
            ],
            verify=_verify_drive,
        ),
        Provider(
            slug="gmail",
            name="Gmail",
            category="Communication",
            description="Search mail and send email. Sending always needs human approval.",
            auth="oauth",
            docs_url="https://developers.google.com/gmail/api/auth/scopes",
            scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/gmail.send",
            ],
            actions=[
                ActionSpec("gmail_search", "Search mail", "read"),
                ActionSpec("gmail_send", "Send an email", "high_impact"),
            ],
            verify=_verify_gmail,
        ),
        Provider(
            slug="rest",
            name="REST API",
            category="Custom",
            description="Connect any HTTPS API. GET calls are read-only; anything else needs approval.",
            auth="token",
            docs_url="https://developer.mozilla.org/en-US/docs/Web/HTTP/Methods",
            multiple=True,
            fields=[
                FieldSpec("base_url", "Base URL", placeholder="https://api.example.com/v1"),
                FieldSpec("header_name", "Auth header name", placeholder="Authorization", required=False),
                FieldSpec(
                    "header_value", "Auth header value", secret=True, placeholder="Bearer …", required=False
                ),
                FieldSpec(
                    "health_path",
                    "Test path (optional)",
                    placeholder="/status",
                    required=False,
                    help="A GET path used to check the connection.",
                ),
            ],
            actions=[ActionSpec("rest_api_request", "Call the API", "read")],
            verify=_verify_rest,
        ),
    ]
}


# Which submitted fields are secrets (encrypted) versus plain config.
def split_fields(provider: Provider, values: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    secrets: dict[str, str] = {}
    config: dict[str, str] = {}
    for f in provider.fields:
        v = (values.get(f.name) or "").strip()
        if f.required and not v:
            raise IntegrationError(f"{f.label} is required")
        if v:
            (secrets if f.secret else config)[f.name] = v
    if provider.slug == "shopify":
        config["shop"] = config.get("shop", "").lower().removeprefix("https://").rstrip("/")
    return secrets, config
