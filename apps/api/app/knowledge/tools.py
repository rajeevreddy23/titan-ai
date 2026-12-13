"""Agent tools for the Knowledge Center."""

import json
from typing import Any

from app.knowledge import embed
from app.knowledge.search import Scope, search
from app.tools.base import Tool, ToolContext, ToolError, schema


async def _requesting_user(ctx: ToolContext) -> str | None:
    async with ctx.pool.acquire() as conn:
        value = await conn.fetchval(
            "select created_by::text from public.tasks where id = coalesce($1::uuid, $2::uuid)",
            ctx.root_task_id,
            ctx.task_id,
        )
    return str(value) if value else None


async def knowledge_search(ctx: ToolContext, args: dict[str, Any]) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        raise ToolError("query is required")
    if not ctx.knowledge_scopes:
        raise ToolError("This employee has no knowledge scopes enabled.")
    scope = Scope(
        organization_id=ctx.organization_id,
        scopes=ctx.knowledge_scopes,
        project_id=ctx.project_id,
        agent_id=ctx.agent_id,
        user_id=await _requesting_user(ctx),
        task_id=ctx.root_task_id,
    )
    async with ctx.pool.acquire() as conn:
        found = await search(conn, scope, query, limit=int(args.get("limit") or 6))
    if not found["results"] and not found["memories"]:
        return json.dumps(
            {"mode": found["mode"], "results": [], "note": "Nothing relevant in the knowledge base."}
        )
    for r in found["results"]:
        r["content"] = r["content"][:1500]
    return json.dumps(found)


async def remember(ctx: ToolContext, args: dict[str, Any]) -> str:
    content = str(args.get("content", "")).strip()[:4000]
    scope = str(args.get("scope", "agent"))
    if not content:
        raise ToolError("content is required")
    if scope not in ctx.knowledge_scopes:
        raise ToolError(f"This employee cannot write to {scope} memory.")
    if scope == "project" and not ctx.project_id:
        raise ToolError("This task has no project.")
    user_id = await _requesting_user(ctx) if scope == "user" else None
    vectors = None
    try:
        vectors = await embed.embed([content])
    except Exception:
        vectors = None
    async with ctx.pool.acquire() as conn:
        await conn.execute(
            """insert into public.memory_records (organization_id, scope, project_id, agent_id, user_id, task_id,
                                                  content, embedding, created_by_agent)
               values ($1::uuid, $2, $3::uuid, $4::uuid, $5::uuid, $6::uuid, $7, $8::extensions.vector, $4::uuid)""",
            ctx.organization_id,
            scope,
            ctx.project_id if scope == "project" else None,
            ctx.agent_id,
            user_id,
            ctx.root_task_id if scope == "task" else None,
            content,
            embed.to_pg(vectors[0]) if vectors else None,
        )
    return f"Saved to {scope} memory."


KNOWLEDGE_TOOLS = [
    Tool(
        name="knowledge_search",
        label="Knowledge search",
        description=(
            "Search the organization's knowledge base (uploaded documents, notes, web pages) and saved memories "
            "within this employee's allowed scopes. Cite the source names you use."
        ),
        input_schema=schema({"query": {"type": "string"}, "limit": {"type": "integer"}}, required=["query"]),
        access="read",
        handler=knowledge_search,
        summarize=lambda a: f"search knowledge for '{a.get('query', '')}'",
    ),
    Tool(
        name="remember",
        label="Remember",
        description="Save a durable fact or decision to memory so future tasks can recall it.",
        input_schema=schema(
            {
                "content": {"type": "string"},
                "scope": {"type": "string", "enum": ["organization", "project", "agent", "user", "task"]},
            }
        ),
        access="write",
        handler=remember,
        summarize=lambda a: f"save to {a.get('scope', 'agent')} memory: {str(a.get('content', ''))[:120]}",
    ),
]
