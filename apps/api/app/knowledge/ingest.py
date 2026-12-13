"""Background ingestion: extract text, chunk, embed, store."""

import logging

import asyncpg

from app import storage
from app.knowledge import embed
from app.knowledge.extract import ExtractionError, chunk, extract_text, fetch_url
from app.tools.base import ToolError

log = logging.getLogger("titan.knowledge")


async def ingest_source(pool: asyncpg.Pool, source_id: str) -> None:
    async with pool.acquire() as conn:
        src = await conn.fetchrow(
            """update public.knowledge_sources set status = 'processing', error = null
               where id = $1::uuid and status in ('pending', 'failed', 'processing')
               returning id::text, organization_id::text as org, name, kind, mime_type, source_url,
                         storage_backend, storage_path""",
            source_id,
        )
        if src is None:
            return
        try:
            if src["kind"] == "url":
                title, text = await fetch_url(src["source_url"])
                if src["name"] == src["source_url"] and title:
                    await conn.execute(
                        "update public.knowledge_sources set name = $2 where id = $1::uuid", source_id, title
                    )
            else:
                data = await storage.get(conn, src["storage_backend"], src["storage_path"])
                text = await extract_text(src["name"], src["mime_type"], data)
            pieces = chunk(text)
            if not pieces:
                raise ExtractionError("No text was found in this source.")
        except Exception as exc:
            message = (
                str(exc)
                if isinstance(exc, ExtractionError | ToolError)
                else f"Processing failed: {exc.__class__.__name__}"
            )
            await conn.execute(
                "update public.knowledge_sources set status = 'failed', error = $2 where id = $1::uuid",
                source_id,
                message[:500],
            )
            return

        vectors: list[list[float]] | None = None
        note = None
        try:
            vectors = await embed.embed(pieces)
        except Exception as exc:  # keep the source usable through keyword search
            log.warning("embedding failed for %s: %s", source_id, exc)
            note = "Embeddings failed; keyword search only."

        async with conn.transaction():
            await conn.execute("delete from public.knowledge_chunks where source_id = $1::uuid", source_id)
            await conn.executemany(
                """insert into public.knowledge_chunks (source_id, organization_id, ord, content, embedding)
                   values ($1::uuid, $2::uuid, $3, $4, $5::extensions.vector)""",
                [
                    (source_id, src["org"], i, piece, embed.to_pg(vectors[i]) if vectors else None)
                    for i, piece in enumerate(pieces)
                ],
            )
            await conn.execute(
                """update public.knowledge_sources set status = 'ready', chunk_count = $2, embedded = $3, error = $4
                   where id = $1::uuid""",
                source_id,
                len(pieces),
                vectors is not None,
                note,
            )
