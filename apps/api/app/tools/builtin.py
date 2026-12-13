"""Built-in tools available to AI employees."""

import io
import ipaddress
import json
import socket
from typing import Any
from urllib.parse import urlparse

import httpx

from app import exports, storage
from app.tools.base import Tool, ToolContext, ToolError, schema

FORMATS = ["markdown", "text", "csv", "json", "html", "code", "docx", "pdf", "xlsx", "pptx"]


async def create_deliverable(ctx: ToolContext, args: dict[str, Any]) -> str:
    fmt = args.get("format", "markdown")
    if fmt not in FORMATS:
        raise ToolError(f"Unsupported format {fmt}. Use one of {', '.join(FORMATS)}")
    content = str(args.get("content", ""))
    if not content.strip():
        raise ToolError("content is empty")
    if len(content) > 2_000_000:
        raise ToolError("content is too large (2 MB limit)")
    name = exports.ensure_extension(str(args.get("filename") or "deliverable").strip()[:150], fmt)
    try:
        data = exports.render(fmt, content)
    except Exception as exc:  # noqa: BLE001 - surface rendering problems to the model
        raise ToolError(f"Could not render {fmt}: {exc}") from exc
    async with ctx.pool.acquire() as conn:
        file_id = await storage.save_generated_file(
            conn,
            organization_id=ctx.organization_id,
            name=name,
            mime=exports.MIME.get(fmt, "application/octet-stream"),
            data=data,
            task_id=ctx.task_id,
            root_task_id=ctx.root_task_id,
            project_id=ctx.project_id,
            agent_id=ctx.agent_id,
        )
    ctx.created_files.append({"id": file_id, "name": name})
    return json.dumps({"file_id": file_id, "name": name, "bytes": len(data)})


async def _load_table(ctx: ToolContext, file_id: str) -> Any:
    import pandas as pd

    async with ctx.pool.acquire() as conn:
        row = await conn.fetchrow(
            """select name, storage_backend, storage_path from public.generated_files
               where id = $1::uuid and organization_id = $2::uuid""",
            file_id,
            ctx.organization_id,
        )
        if row is None:
            row = (
                await conn.fetchrow(
                    """select name, storage_backend, storage_path from public.knowledge_sources
                   where id = $1::uuid and organization_id = $2::uuid""",
                    file_id,
                    ctx.organization_id,
                )
                if await conn.fetchval("select to_regclass('public.knowledge_sources') is not null")
                else None
            )
        if row is None:
            raise ToolError("File not found in this organization")
        data = await storage.get(conn, row["storage_backend"], row["storage_path"])
    name = row["name"].lower()
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(data))
    if name.endswith(".json"):
        return pd.read_json(io.BytesIO(data))
    return pd.read_csv(io.BytesIO(data))


async def analyze_dataset(ctx: ToolContext, args: dict[str, Any]) -> str:
    df = await _load_table(ctx, args["file_id"])
    out: dict[str, Any] = {"rows": int(len(df)), "columns": [str(c) for c in df.columns]}
    op = args.get("operation", "profile")
    if op == "profile":
        out["dtypes"] = {str(k): str(v) for k, v in df.dtypes.items()}
        out["missing"] = {str(k): int(v) for k, v in df.isna().sum().items() if v}
        out["describe"] = json.loads(df.describe(include="all").fillna("").astype(str).to_json())
        out["head"] = json.loads(df.head(10).to_json(orient="records", date_format="iso"))
    elif op == "group":
        by, column, agg = args.get("group_by"), args.get("column"), args.get("aggregate") or "sum"
        if by not in df.columns or column not in df.columns:
            raise ToolError("group_by and column must be existing column names")
        result = df.groupby(by)[column].agg(agg).sort_values(ascending=False).head(50)
        out["result"] = {str(k): (float(v) if v == v else None) for k, v in result.items()}
    elif op == "correlation":
        out["correlation"] = json.loads(df.select_dtypes("number").corr().round(4).to_json())
    elif op == "anomalies":
        column = args.get("column")
        if column not in df.columns:
            raise ToolError("column must be an existing numeric column")
        series = df[column]
        z = (series - series.mean()) / (series.std() or 1)
        rows = df[abs(z) > 3].head(20)
        out["anomalies"] = json.loads(rows.to_json(orient="records", date_format="iso"))
        out["method"] = "z-score above 3"
    else:
        raise ToolError("operation must be profile, group, correlation or anomalies")
    text = json.dumps(out, default=str)
    return text[:60_000]


async def create_chart(ctx: ToolContext, args: dict[str, Any]) -> str:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = [str(x) for x in args["labels"]][:100]
    values = [float(v) for v in args["values"]][:100]
    if len(labels) != len(values) or not labels:
        raise ToolError("labels and values must be non-empty and the same length")
    kind = args.get("kind", "bar")
    fig, ax = plt.subplots(figsize=(9, 5), dpi=144)
    if kind == "line":
        ax.plot(labels, values, color="#2f74f5", linewidth=2)
    elif kind == "pie":
        ax.pie(values, labels=labels, autopct="%1.0f%%")
    else:
        ax.bar(labels, values, color="#2f74f5")
    ax.set_title(str(args.get("title", ""))[:120])
    if kind != "pie":
        ax.set_ylabel(str(args.get("y_label", ""))[:60])
        ax.spines[["top", "right"]].set_visible(False)
        plt.xticks(rotation=30, ha="right")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    name = exports.ensure_extension(str(args.get("filename") or "chart")[:100], "png")
    async with ctx.pool.acquire() as conn:
        file_id = await storage.save_generated_file(
            conn,
            organization_id=ctx.organization_id,
            name=name,
            mime="image/png",
            data=buf.getvalue(),
            task_id=ctx.task_id,
            root_task_id=ctx.root_task_id,
            project_id=ctx.project_id,
            agent_id=ctx.agent_id,
        )
    ctx.created_files.append({"id": file_id, "name": name})
    return json.dumps({"file_id": file_id, "name": name})


def _public_host(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ToolError("Only http(s) URLs are allowed")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as exc:
        raise ToolError("Host could not be resolved") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ToolError("Requests to private or internal addresses are blocked")


async def http_request(ctx: ToolContext, args: dict[str, Any]) -> str:
    url = str(args["url"])
    method = str(args.get("method", "GET")).upper()
    _public_host(url)
    body = args.get("body") or None
    async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
        resp = await client.request(
            method,
            url,
            content=body.encode() if isinstance(body, str) else None,
            headers={"User-Agent": "TITAN-AI/1.0"},
        )
    return json.dumps(
        {
            "status": resp.status_code,
            "content_type": resp.headers.get("content-type"),
            "body": resp.text[:20_000],
        }
    )


async def send_notification(ctx: ToolContext, args: dict[str, Any]) -> str:
    async with ctx.pool.acquire() as conn:
        await conn.execute(
            """insert into public.notifications (organization_id, kind, title, body, link)
               values ($1::uuid, 'agent', $2, $3, $4)""",
            ctx.organization_id,
            f"{ctx.agent_name}: {str(args['title'])[:120]}",
            str(args.get("body", ""))[:2000],
            f"/command-center/{ctx.root_task_id or ctx.task_id}",
        )
    return "Notification posted to the organization."


BUILTIN_TOOLS: list[Tool] = [
    Tool(
        name="web_search",
        label="Web search",
        description="Search the web for current information with citations.",
        input_schema={},
        access="read",
        server=True,
    ),
    Tool(
        name="web_fetch",
        label="Web fetch",
        description="Read the content of a web page whose URL appears in the conversation.",
        input_schema={},
        access="read",
        server=True,
    ),
    Tool(
        name="create_deliverable",
        label="Create deliverable",
        description=(
            "Save a file deliverable linked to this task. Write the content as Markdown for markdown, html, "
            "docx, pdf and pptx (each '#' or '##' heading becomes a slide), as CSV text for csv and xlsx, "
            "or as raw text for code, json and text."
        ),
        input_schema=schema(
            {
                "filename": {"type": "string", "description": "File name, extension optional"},
                "format": {"type": "string", "enum": FORMATS},
                "content": {"type": "string"},
            }
        ),
        access="read",
        handler=create_deliverable,
        summarize=lambda a: f"Created {a.get('filename', 'a file')}",
    ),
    Tool(
        name="analyze_dataset",
        label="Analyze dataset",
        description=(
            "Analyze an uploaded CSV, Excel or JSON file by id. operation: profile (columns, types, stats, "
            "sample), group (aggregate column by group_by), correlation, or anomalies (z-score on column)."
        ),
        input_schema=schema(
            {
                "file_id": {"type": "string"},
                "operation": {"type": "string", "enum": ["profile", "group", "correlation", "anomalies"]},
                "group_by": {"type": "string"},
                "column": {"type": "string"},
                "aggregate": {"type": "string", "enum": ["sum", "mean", "count", "min", "max", "median"]},
            },
            required=["file_id", "operation"],
        ),
        access="read",
        handler=analyze_dataset,
        summarize=lambda a: f"Analyzed dataset ({a.get('operation')})",
    ),
    Tool(
        name="create_chart",
        label="Create chart",
        description="Render a bar, line or pie chart PNG from labels and values computed earlier.",
        input_schema=schema(
            {
                "title": {"type": "string"},
                "kind": {"type": "string", "enum": ["bar", "line", "pie"]},
                "labels": {"type": "array", "items": {"type": "string"}},
                "values": {"type": "array", "items": {"type": "number"}},
                "y_label": {"type": "string"},
                "filename": {"type": "string"},
            },
            required=["title", "kind", "labels", "values"],
        ),
        access="read",
        handler=create_chart,
        summarize=lambda a: f"Charted {a.get('title', '')}",
    ),
    Tool(
        name="http_request",
        label="HTTP request",
        description="Call an external REST API. GET is read-only; other methods change external systems.",
        input_schema=schema(
            {
                "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                "url": {"type": "string"},
                "body": {"type": "string"},
            },
            required=["method", "url"],
        ),
        access="external",
        handler=http_request,
        summarize=lambda a: f"{a.get('method', 'GET')} {a.get('url', '')}",
    ),
    Tool(
        name="send_notification",
        label="Send notification",
        description="Post a notification to the organization's members inside TITAN.",
        input_schema=schema({"title": {"type": "string"}, "body": {"type": "string"}}),
        access="write",
        handler=send_notification,
        summarize=lambda a: f"Notify: {a.get('title', '')}",
    ),
]


def effective_access(tool: Tool, args: dict[str, Any]) -> str:
    """Some tools are riskier depending on their input."""
    if tool.name in ("http_request", "rest_api_request") and str(args.get("method", "GET")).upper() != "GET":
        return "high_impact"
    return tool.access
