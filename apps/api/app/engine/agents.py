"""Creating employees from templates and making sure each organization has its system employees."""

import asyncpg

from app.db import Connection

SYSTEM_TEMPLATES = ["commander", "quality-assurance"]
STARTER_TEAM = [
    "research-agent",
    "business-manager",
    "finance-analyst",
    "marketing-strategist",
    "content-creator",
    "data-analyst",
    "developer-agent",
    "report-writer",
]


async def create_from_template(
    conn: Connection,
    organization_id: str,
    slug: str,
    created_by: str | None = None,
    system: bool = False,
    name: str | None = None,
) -> str:
    tpl = await conn.fetchrow("select * from public.agent_templates where slug = $1", slug)
    if tpl is None:
        raise ValueError(f"Unknown template {slug}")
    agent_id: str = await conn.fetchval(
        """
        insert into public.agents (organization_id, template_slug, name, avatar, department, designation,
          description, system_instructions, model, is_system, created_by)
        values ($1::uuid, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11::uuid)
        returning id::text
        """,
        organization_id,
        slug,
        name or tpl["name"],
        tpl["avatar"],
        tpl["department"],
        tpl["designation"],
        tpl["description"],
        tpl["system_instructions"],
        tpl["default_model"],
        system,
        created_by,
    )
    for tool in tpl["default_tools"]:
        await conn.execute(
            "insert into public.agent_tools (agent_id, organization_id, tool_name) values ($1::uuid, $2::uuid, $3)",
            agent_id,
            organization_id,
            tool,
        )
    return agent_id


async def ensure_workforce(conn: Connection, organization_id: str) -> None:
    """System employees always exist; an empty workforce gets a starter team so objectives can run."""
    for slug in SYSTEM_TEMPLATES:
        exists = await conn.fetchval(
            "select 1 from public.agents where organization_id = $1::uuid and template_slug = $2 and is_system",
            organization_id,
            slug,
        )
        if not exists:
            await create_from_template(conn, organization_id, slug, system=True)
    has_team = await conn.fetchval(
        "select 1 from public.agents where organization_id = $1::uuid and not is_system limit 1",
        organization_id,
    )
    if not has_team:
        for slug in STARTER_TEAM:
            await create_from_template(conn, organization_id, slug)


async def system_agent(conn: Connection, organization_id: str, slug: str) -> asyncpg.Record:
    row = await conn.fetchrow(
        """select id::text, name, model, effort, system_instructions, designation from public.agents
           where organization_id = $1::uuid and template_slug = $2 and is_system""",
        organization_id,
        slug,
    )
    if row is None:
        await ensure_workforce(conn, organization_id)
        return await system_agent(conn, organization_id, slug)
    return row
