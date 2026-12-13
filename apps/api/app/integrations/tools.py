"""Agent tools backed by connected integrations. Every call is recorded in the
integration activity history with its real outcome."""

import base64
import json
from email.message import EmailMessage
from typing import Any

import httpx

from app.integrations import service
from app.integrations.providers import PROVIDERS, IntegrationError, check, shopify_url
from app.tools.base import Tool, ToolContext, ToolError, schema

MAX_OUT = 12000


def _out(data: Any) -> str:
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, default=str)
    return text[:MAX_OUT] + ("\n…(truncated)" if len(text) > MAX_OUT else "")


async def _run(
    ctx: ToolContext,
    provider_slug: str,
    action: str,
    access: str,
    detail: str,
    fn: Any,
    label: str | None = None,
) -> str:
    """Load the connection, run fn(client, creds, config, headers), and record the outcome."""
    provider = PROVIDERS[provider_slug]
    integration_id = None
    try:
        row, creds = await service.load(ctx.pool, ctx.organization_id, provider_slug, label)
        integration_id = row["id"]
        config = creds.pop("_config")
        async with service.http_client() as client:
            result, summary = await fn(client, creds, config, provider.headers(creds, config))
    except (IntegrationError, ToolError) as exc:
        await _record(ctx, integration_id, provider_slug, action, access, "failed", f"{detail}: {exc}")
        raise ToolError(str(exc)) from exc
    except httpx.HTTPError as exc:
        await _record(
            ctx, integration_id, provider_slug, action, access, "failed", f"{detail}: {type(exc).__name__}"
        )
        raise ToolError(f"Could not reach {provider.name}") from exc
    await _record(ctx, integration_id, provider_slug, action, access, "success", f"{detail}: {summary}")
    return _out(result)


async def _record(
    ctx: ToolContext,
    integration_id: str | None,
    provider: str,
    action: str,
    access: str,
    status: str,
    detail: str,
) -> None:
    async with ctx.pool.acquire() as conn:
        await service.record_activity(
            conn,
            organization_id=ctx.organization_id,
            integration_id=integration_id,
            provider=provider,
            action=action,
            access=access,
            status=status,
            detail=detail,
            agent_id=ctx.agent_id,
            task_id=ctx.task_id,
        )
        if integration_id and status == "success":
            await conn.execute(
                "update public.integrations set last_used_at = now() where id = $1::uuid", integration_id
            )


def _repo(args: dict[str, Any]) -> str:
    repo = str(args["repo"]).strip()
    if repo.count("/") != 1 or any(c in repo for c in " ?#"):
        raise ToolError("repo must look like owner/name")
    return repo


# --- GitHub ----------------------------------------------------------------------


async def github_list_issues(ctx: ToolContext, args: dict[str, Any]) -> str:
    repo = _repo(args)

    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        r = check(
            await c.get(
                f"https://api.github.com/repos/{repo}/issues",
                headers=h,
                params={"state": args.get("state", "open"), "per_page": 30},
            ),
            "GitHub",
        )
        items = [
            {
                "number": i["number"],
                "title": i["title"],
                "state": i["state"],
                "user": i["user"]["login"],
                "labels": [lb["name"] for lb in i.get("labels", [])],
                "url": i["html_url"],
                "is_pull_request": "pull_request" in i,
            }
            for i in r.json()
        ]
        return items, f"{len(items)} issues"

    return await _run(ctx, "github", "List issues", "read", repo, fn)


async def github_read_file(ctx: ToolContext, args: dict[str, Any]) -> str:
    repo = _repo(args)
    path = str(args["path"]).lstrip("/")

    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        params = {"ref": args["ref"]} if args.get("ref") else None
        r = check(
            await c.get(f"https://api.github.com/repos/{repo}/contents/{path}", headers=h, params=params),
            "GitHub",
        )
        body = r.json()
        if isinstance(body, list):
            return [
                {"name": e["name"], "type": e["type"], "path": e["path"]} for e in body
            ], f"{len(body)} entries"
        content = base64.b64decode(body.get("content", "")).decode("utf-8", errors="replace")
        return content, f"{len(content)} chars"

    return await _run(ctx, "github", "Read file", "read", f"{repo}/{path}", fn)


async def github_create_issue(ctx: ToolContext, args: dict[str, Any]) -> str:
    repo = _repo(args)

    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        r = check(
            await c.post(
                f"https://api.github.com/repos/{repo}/issues",
                headers=h,
                json={"title": args["title"], "body": args.get("body", "")},
            ),
            "GitHub",
        )
        body = r.json()
        return {"number": body["number"], "url": body["html_url"]}, f"#{body['number']}"

    return await _run(ctx, "github", "Create issue", "external", repo, fn)


# --- Slack -----------------------------------------------------------------------


async def slack_list_channels(ctx: ToolContext, args: dict[str, Any]) -> str:
    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        r = check(
            await c.get(
                "https://slack.com/api/conversations.list",
                headers=h,
                params={"limit": 200, "exclude_archived": "true"},
            ),
            "Slack",
        )
        items = [
            {"id": ch["id"], "name": ch["name"], "is_member": ch.get("is_member")}
            for ch in r.json()["channels"]
        ]
        return items, f"{len(items)} channels"

    return await _run(ctx, "slack", "List channels", "read", "conversations.list", fn)


async def slack_post_message(ctx: ToolContext, args: dict[str, Any]) -> str:
    channel = str(args["channel"]).lstrip("#")

    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        r = check(
            await c.post(
                "https://slack.com/api/chat.postMessage",
                headers=h,
                json={"channel": channel, "text": args["text"]},
            ),
            "Slack",
        )
        body = r.json()
        return {"channel": body.get("channel"), "ts": body.get("ts")}, f"posted to {channel}"

    return await _run(ctx, "slack", "Post message", "external", f"#{channel}", fn)


# --- Notion ----------------------------------------------------------------------


def _notion_title(page: dict[str, Any]) -> str:
    for prop in page.get("properties", {}).values():
        if prop.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in prop.get("title", []))
    return "(untitled)"


async def notion_search(ctx: ToolContext, args: dict[str, Any]) -> str:
    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        r = check(
            await c.post(
                "https://api.notion.com/v1/search", headers=h, json={"query": args["query"], "page_size": 20}
            ),
            "Notion",
        )
        items = [
            {"id": p["id"], "type": p["object"], "title": _notion_title(p), "url": p.get("url")}
            for p in r.json().get("results", [])
        ]
        return items, f"{len(items)} results"

    return await _run(ctx, "notion", "Search", "read", str(args["query"])[:80], fn)


async def notion_create_page(ctx: ToolContext, args: dict[str, Any]) -> str:
    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        paragraphs = [p for p in str(args.get("content", "")).split("\n\n") if p.strip()][:90]
        children = [
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {"rich_text": [{"type": "text", "text": {"content": p[:1900]}}]},
            }
            for p in paragraphs
        ]
        r = check(
            await c.post(
                "https://api.notion.com/v1/pages",
                headers=h,
                json={
                    "parent": {"page_id": args["parent_page_id"]},
                    "properties": {"title": {"title": [{"text": {"content": args["title"][:200]}}]}},
                    "children": children,
                },
            ),
            "Notion",
        )
        return {"id": r.json()["id"], "url": r.json().get("url")}, "page created"

    return await _run(ctx, "notion", "Create page", "write", str(args["title"])[:80], fn)


# --- Shopify ---------------------------------------------------------------------


async def _shopify(ctx: ToolContext, action: str, query: str, variables: dict[str, Any], key: str) -> str:
    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        r = check(
            await c.post(shopify_url(config), headers=h, json={"query": query, "variables": variables}),
            "Shopify",
        )
        body = r.json()
        if body.get("errors"):
            raise IntegrationError(f"Shopify error: {str(body['errors'])[:300]}")
        nodes = [e["node"] for e in body["data"][key]["edges"]]
        return nodes, f"{len(nodes)} {key}"

    return await _run(ctx, "shopify", action, "read", key, fn)


async def shopify_list_orders(ctx: ToolContext, args: dict[str, Any]) -> str:
    q = """query($n: Int!, $q: String) { orders(first: $n, query: $q, sortKey: CREATED_AT, reverse: true) { edges { node {
      name createdAt displayFinancialStatus displayFulfillmentStatus
      totalPriceSet { shopMoney { amount currencyCode } } customer { displayName } } } } }"""
    return await _shopify(
        ctx,
        "List orders",
        q,
        {"n": min(int(args.get("limit", 20)), 100), "q": args.get("query") or None},
        "orders",
    )


async def shopify_list_products(ctx: ToolContext, args: dict[str, Any]) -> str:
    q = """query($n: Int!, $q: String) { products(first: $n, query: $q) { edges { node {
      title status totalInventory handle priceRangeV2 { minVariantPrice { amount currencyCode } } } } } }"""
    return await _shopify(
        ctx,
        "List products",
        q,
        {"n": min(int(args.get("limit", 20)), 100), "q": args.get("query") or None},
        "products",
    )


# --- Google Drive ----------------------------------------------------------------


async def drive_search(ctx: ToolContext, args: dict[str, Any]) -> str:
    term = str(args["query"]).replace("\\", "\\\\").replace("'", "\\'")

    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        r = check(
            await c.get(
                "https://www.googleapis.com/drive/v3/files",
                headers=h,
                params={
                    "q": f"fullText contains '{term}' and trashed = false",
                    "pageSize": 20,
                    "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
                },
            ),
            "Google Drive",
        )
        files = r.json().get("files", [])
        return files, f"{len(files)} files"

    return await _run(ctx, "google_drive", "Search files", "read", str(args["query"])[:80], fn)


EXPORTS = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
    "application/vnd.google-apps.presentation": "text/plain",
}


async def drive_read_file(ctx: ToolContext, args: dict[str, Any]) -> str:
    file_id = str(args["file_id"])
    if not file_id.replace("-", "").replace("_", "").isalnum():
        raise ToolError("Invalid file id")

    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        base = f"https://www.googleapis.com/drive/v3/files/{file_id}"
        meta = check(
            await c.get(base, headers=h, params={"fields": "name,mimeType,size"}), "Google Drive"
        ).json()
        mime = meta["mimeType"]
        if mime in EXPORTS:
            r = check(
                await c.get(f"{base}/export", headers=h, params={"mimeType": EXPORTS[mime]}), "Google Drive"
            )
            text = r.text
        elif mime.startswith("text/") or mime in ("application/json", "text/csv"):
            text = check(await c.get(base, headers=h, params={"alt": "media"}), "Google Drive").text
        else:
            raise IntegrationError(
                f"{meta['name']} is a {mime} file; only Google Docs, Sheets, Slides and text files can be read."
            )
        return f"# {meta['name']}\n\n{text}", meta["name"]

    return await _run(ctx, "google_drive", "Read file", "read", file_id, fn)


# --- Gmail -----------------------------------------------------------------------


async def gmail_search(ctx: ToolContext, args: dict[str, Any]) -> str:
    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        base = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
        ids = check(
            await c.get(base, headers=h, params={"q": args["query"], "maxResults": 10}), "Gmail"
        ).json()
        out = []
        for m in ids.get("messages", []):
            msg = check(
                await c.get(
                    f"{base}/{m['id']}",
                    headers=h,
                    params={"format": "metadata", "metadataHeaders": ["From", "To", "Subject", "Date"]},
                ),
                "Gmail",
            ).json()
            headers = {x["name"]: x["value"] for x in msg.get("payload", {}).get("headers", [])}
            out.append({"id": m["id"], "snippet": msg.get("snippet"), **headers})
        return out, f"{len(out)} messages"

    return await _run(ctx, "gmail", "Search mail", "read", str(args["query"])[:80], fn)


async def gmail_send(ctx: ToolContext, args: dict[str, Any]) -> str:
    to = str(args["to"]).strip()
    if "@" not in to or any(ch in to for ch in "\r\n"):
        raise ToolError("Invalid recipient")

    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = str(args["subject"]).replace("\n", " ")[:250]
        msg.set_content(str(args["body"]))
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        r = check(
            await c.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", headers=h, json={"raw": raw}
            ),
            "Gmail",
        )
        return {"id": r.json()["id"], "to": to}, f"sent to {to}"

    return await _run(ctx, "gmail", "Send email", "high_impact", to, fn)


# --- Generic REST ----------------------------------------------------------------


async def rest_api_request(ctx: ToolContext, args: dict[str, Any]) -> str:
    from app.tools.builtin import _public_host

    method = str(args.get("method", "GET")).upper()
    path = str(args.get("path", ""))
    access = "read" if method == "GET" else "high_impact"

    async def fn(c, creds, config, h):  # type: ignore[no-untyped-def]
        url = str(config["base_url"]).rstrip("/") + "/" + path.lstrip("/")
        _public_host(url)
        body = args.get("body")
        headers = h | ({"Content-Type": "application/json"} if body else {})
        r = await c.request(
            method, url, headers=headers, content=body.encode() if isinstance(body, str) and body else None
        )
        if r.status_code >= 400:
            raise IntegrationError(f"API returned {r.status_code}: {r.text[:300]}")
        return f"HTTP {r.status_code}\n{r.text}", f"HTTP {r.status_code}"

    return await _run(
        ctx, "rest", f"{method} request", access, f"{method} {path}"[:120], fn, label=args.get("connection")
    )


def _t(
    name: str,
    label: str,
    description: str,
    props: dict[str, Any],
    required: list[str] | None,
    access: str,
    handler: Any,
    summarize: Any,
) -> Tool:
    return Tool(
        name=name,
        label=label,
        description=description,
        input_schema=schema(props, required),
        access=access,
        handler=handler,
        summarize=summarize,
    )  # type: ignore[arg-type]


S = {"type": "string"}
INTEGRATION_TOOLS = [
    _t(
        "github_list_issues",
        "GitHub: list issues",
        "List issues and pull requests in a GitHub repository.",
        {
            "repo": S | {"description": "owner/name"},
            "state": {"type": "string", "enum": ["open", "closed", "all"]},
        },
        ["repo"],
        "read",
        github_list_issues,
        lambda a: f"Listed issues in {a.get('repo')}",
    ),
    _t(
        "github_read_file",
        "GitHub: read file",
        "Read a file (or list a folder) in a GitHub repository.",
        {"repo": S, "path": S, "ref": S | {"description": "branch, tag or commit (optional)"}},
        ["repo", "path"],
        "read",
        github_read_file,
        lambda a: f"Read {a.get('repo')}/{a.get('path')}",
    ),
    _t(
        "github_create_issue",
        "GitHub: create issue",
        "Open a new issue in a GitHub repository.",
        {"repo": S, "title": S, "body": S},
        ["repo", "title"],
        "external",
        github_create_issue,
        lambda a: f'Create issue "{a.get("title")}" in {a.get("repo")}',
    ),
    _t(
        "slack_list_channels",
        "Slack: list channels",
        "List Slack channels the app can see.",
        {},
        [],
        "read",
        slack_list_channels,
        lambda a: "Listed Slack channels",
    ),
    _t(
        "slack_post_message",
        "Slack: post message",
        "Post a message to a Slack channel.",
        {"channel": S | {"description": "channel id or name"}, "text": S},
        None,
        "external",
        slack_post_message,
        lambda a: f"Post to #{str(a.get('channel', '')).lstrip('#')}",
    ),
    _t(
        "notion_search",
        "Notion: search",
        "Search Notion pages and databases shared with the integration.",
        {"query": S},
        None,
        "read",
        notion_search,
        lambda a: f'Searched Notion for "{a.get("query")}"',
    ),
    _t(
        "notion_create_page",
        "Notion: create page",
        "Create a Notion page under a parent page.",
        {"parent_page_id": S, "title": S, "content": S},
        ["parent_page_id", "title"],
        "write",
        notion_create_page,
        lambda a: f'Create Notion page "{a.get("title")}"',
    ),
    _t(
        "shopify_list_orders",
        "Shopify: list orders",
        "List recent store orders (Shopify search syntax in query).",
        {"query": S, "limit": {"type": "integer"}},
        [],
        "read",
        shopify_list_orders,
        lambda a: "Listed Shopify orders",
    ),
    _t(
        "shopify_list_products",
        "Shopify: list products",
        "List store products with price and inventory.",
        {"query": S, "limit": {"type": "integer"}},
        [],
        "read",
        shopify_list_products,
        lambda a: "Listed Shopify products",
    ),
    _t(
        "drive_search",
        "Drive: search",
        "Full-text search in Google Drive.",
        {"query": S},
        None,
        "read",
        drive_search,
        lambda a: f'Searched Drive for "{a.get("query")}"',
    ),
    _t(
        "drive_read_file",
        "Drive: read file",
        "Read a Google Doc, Sheet, Slides or text file by id.",
        {"file_id": S},
        None,
        "read",
        drive_read_file,
        lambda a: "Read a Drive file",
    ),
    _t(
        "gmail_search",
        "Gmail: search",
        "Search the connected mailbox (Gmail search syntax).",
        {"query": S},
        None,
        "read",
        gmail_search,
        lambda a: f'Searched mail for "{a.get("query")}"',
    ),
    _t(
        "gmail_send",
        "Gmail: send email",
        "Send an email from the connected Gmail account.",
        {"to": S, "subject": S, "body": S},
        None,
        "high_impact",
        gmail_send,
        lambda a: f"Send email to {a.get('to')}",
    ),
    _t(
        "rest_api_request",
        "REST API: request",
        "Call a connected REST API. GET is read-only; other methods need approval.",
        {
            "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
            "path": S,
            "body": S,
            "connection": S | {"description": "connection name when several REST APIs are connected"},
        },
        ["method", "path"],
        "read",
        rest_api_request,
        lambda a: f"{a.get('method', 'GET')} {a.get('path', '')}",
    ),
]
