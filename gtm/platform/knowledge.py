"""Search the Drive knowledge index the legacy app builds (Qdrant, OpenAI or Azure OpenAI embeddings), read-only.

The same collection, scopes and embedding model as ``app/services/knowledge_search.py``:
a person searches their own folder plus the workspace folder. Embedding one
query costs a fraction of a cent and only happens when someone asks.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from gtm.platform.config import get_settings
from gtm.platform.errors import BadRequest


@dataclass(frozen=True)
class Snippet:
    file: str
    url: str | None
    text: str
    score: float


def _azure() -> bool:
    s = get_settings()
    explicit = s.embeddings_provider.strip().lower()
    if explicit in {"openai", "azure"}:
        return explicit == "azure"
    return bool(s.azure_openai_api_key and s.azure_openai_endpoint and s.azure_openai_embed_deployment)


async def _embed(query: str) -> list[float]:
    import openai

    s = get_settings()
    if _azure():
        async with openai.AsyncAzureOpenAI(api_key=s.azure_openai_api_key, azure_endpoint=s.azure_openai_endpoint, api_version=s.azure_openai_api_version) as client:
            response = await client.embeddings.create(model=s.azure_openai_embed_deployment, input=[query], dimensions=s.azure_openai_embed_dims)
    else:
        if not s.openai_api_key:
            raise BadRequest("Drive search isn't set up on this server (no embeddings key).")
        async with openai.AsyncOpenAI(api_key=s.openai_api_key) as client:
            response = await client.embeddings.create(model=s.openai_embed_model, input=[query], dimensions=s.openai_embed_dims)
    return list(response.data[0].embedding)


async def search(query: str, user_id: uuid.UUID, limit: int = 6) -> list[Snippet]:
    from qdrant_client import AsyncQdrantClient
    from qdrant_client.http import models

    s = get_settings()
    if not s.qdrant_url:
        raise BadRequest("Drive search isn't set up on this server.")
    vector = await _embed(query)
    scope = models.Filter(should=[
        models.FieldCondition(key="owner_user_id", match=models.MatchValue(value=str(user_id))),
        models.FieldCondition(key="is_admin", match=models.MatchValue(value=True)),
    ])  # fmt: skip
    client = AsyncQdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None, timeout=15)
    try:
        result = await client.query_points(collection_name=s.qdrant_collection, query=vector, limit=limit, query_filter=scope, with_payload=True)
    except Exception as error:  # noqa: BLE001 - an unreachable index is an answer, not a crash
        raise BadRequest("Drive search is unavailable right now.") from error
    finally:
        await client.close()
    return [
        Snippet(file=str((p.payload or {}).get("source_name") or "Drive file"), url=(p.payload or {}).get("drive_url"),
                text=str((p.payload or {}).get("text") or "")[:900], score=round(float(p.score), 3))
        for p in result.points
    ]  # fmt: skip
