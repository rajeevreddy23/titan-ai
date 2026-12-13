"""Embeddings through Gemini (gemini-embedding-001 at 768 dimensions).

Anthropic has no embeddings endpoint, so without a Gemini key the Knowledge Center uses
full-text search only and says so; it never stores fake vectors.
"""

import httpx

from app.config import get_settings

MODEL = "gemini-embedding-001"
DIMENSIONS = 768
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"


def available() -> bool:
    return bool(get_settings().gemini_api_key)


async def embed(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]] | None:
    if not available() or not texts:
        return None
    out: list[list[float]] = []
    async with httpx.AsyncClient(timeout=60) as client:
        for start in range(0, len(texts), 100):
            batch = texts[start : start + 100]
            resp = await client.post(
                URL.format(model=MODEL),
                headers={"x-goog-api-key": get_settings().gemini_api_key},
                json={
                    "requests": [
                        {
                            "model": f"models/{MODEL}",
                            "content": {"parts": [{"text": t[:8000]}]},
                            "taskType": task_type,
                            "outputDimensionality": DIMENSIONS,
                        }
                        for t in batch
                    ]
                },
            )
            resp.raise_for_status()
            out.extend(e["values"] for e in resp.json()["embeddings"])
    return out


def to_pg(vector: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vector) + "]"
