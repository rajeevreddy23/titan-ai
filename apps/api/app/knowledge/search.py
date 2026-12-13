"""Scoped hybrid search over knowledge chunks and memory records."""

from dataclasses import dataclass
from typing import Any

from app.db import Connection
from app.knowledge import embed


@dataclass
class Scope:
    organization_id: str
    scopes: list[str]
    project_id: str | None = None
    agent_id: str | None = None
    user_id: str | None = None
    task_id: str | None = None


SOURCE_FILTER = """
    s.organization_id = $1::uuid and s.status = 'ready' and (
      ('organization' = any($2::text[]) and s.scope = 'organization')
      or ('project' = any($2::text[]) and s.scope = 'project' and s.project_id = $3::uuid)
      or ('agent' = any($2::text[]) and s.scope = 'agent' and s.agent_id = $4::uuid)
      or ('user' = any($2::text[]) and s.scope = 'user' and s.owner_user_id = $5::uuid))
"""

MEMORY_FILTER = """
    m.organization_id = $1::uuid and (
      ('organization' = any($2::text[]) and m.scope = 'organization')
      or ('project' = any($2::text[]) and m.scope = 'project' and m.project_id = $3::uuid)
      or ('agent' = any($2::text[]) and m.scope = 'agent' and m.agent_id = $4::uuid)
      or ('user' = any($2::text[]) and m.scope = 'user' and m.user_id = $5::uuid)
      or ('task' = any($2::text[]) and m.scope = 'task' and m.task_id = $6::uuid))
"""


async def search(conn: Connection, scope: Scope, query: str, limit: int = 8) -> dict[str, Any]:
    args = (
        scope.organization_id,
        scope.scopes,
        scope.project_id,
        scope.agent_id,
        scope.user_id,
        scope.task_id,
    )
    vector = None
    try:
        vectors = await embed.embed([query], task_type="RETRIEVAL_QUERY")
        vector = embed.to_pg(vectors[0]) if vectors else None
    except Exception:
        vector = None

    if vector:
        # Semantic ranking, with keyword matches as a tie-breaker for chunks lacking embeddings.
        chunks = await conn.fetch(
            f"""select c.content, s.name as source, s.id::text as source_id, s.scope::text as scope,
                       case when c.embedding is null then ts_rank(c.tsv, websearch_to_tsquery('english', $6)) * 0.5
                            else 1 - (c.embedding operator(extensions.<=>) $7::extensions.vector) end as score
                from public.knowledge_chunks c join public.knowledge_sources s on s.id = c.source_id
                where {SOURCE_FILTER} and (c.embedding is not null or c.tsv @@ websearch_to_tsquery('english', $6))
                order by score desc limit $8""",
            *args[:5],
            query,
            vector,
            limit,
        )
        mode = "semantic"
    else:
        chunks = await conn.fetch(
            f"""select c.content, s.name as source, s.id::text as source_id, s.scope::text as scope,
                       ts_rank(c.tsv, websearch_to_tsquery('english', $6)) as score
                from public.knowledge_chunks c join public.knowledge_sources s on s.id = c.source_id
                where {SOURCE_FILTER} and c.tsv @@ websearch_to_tsquery('english', $6)
                order by score desc limit $7""",
            *args[:5],
            query,
            limit,
        )
        mode = "keyword"
    memories = await conn.fetch(
        f"""select m.content, m.scope, m.created_at, ts_rank(m.tsv, websearch_to_tsquery('english', $7)) as score
            from public.memory_records m
            where {MEMORY_FILTER} and m.tsv @@ websearch_to_tsquery('english', $7)
            order by score desc, m.created_at desc limit 5""",
        *args,
        query,
    )
    return {
        "mode": mode,
        "results": [
            {
                "source": r["source"],
                "source_id": r["source_id"],
                "scope": r["scope"],
                "score": round(float(r["score"] or 0), 4),
                "content": r["content"],
            }
            for r in chunks
        ],
        "memories": [{"scope": m["scope"], "content": m["content"]} for m in memories],
    }
