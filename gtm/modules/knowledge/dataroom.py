"""The Data room, kept as team knowledge so Zippy can read what's inside it, not just titles.

The reader (app/services/data_room_knowledge.py, which holds the Google access) hands over one entry per asset: a row
of an index sheet (a deck, a doc, a demo video) with the text of the file it links to when that's a Doc, Slides, Sheet
or PDF. Each is a "lookup" source: search_knowledge finds its passages and links the asset; none of it goes in the
standing brief. They're kept apart from the sources people add by hand (Settings → Team knowledge doesn't list them),
and the reader removes any whose row or file has gone.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.knowledge import text
from gtm.modules.knowledge.models import ChunkRecord, SourceRecord
from gtm.modules.knowledge.service import _set_content
from gtm.platform.types import UtcDatetime

ORIGIN = "dataroom"
MAX_CHARS = 300_000
# The Data room's categories, as team knowledge kinds.
KINDS = {"decks": "product", "documentation": "product", "demo_recordings": "product", "post_poc_collaterals": "case_studies",
         "videos": "case_studies", "case_studies": "case_studies", "battlecards": "competitors", "competitors": "competitors"}  # fmt: skip


def kind_for(category: str | None) -> str:
    return KINDS.get((category or "").lower(), "other")


async def existing(session: AsyncSession) -> dict[str, SourceRecord]:
    rows = await session.scalars(select(SourceRecord).where(SourceRecord.origin == ORIGIN))
    return {row.remote_id or "": row for row in rows}


def _now() -> datetime:
    return datetime.now(UTC)


async def keep(session: AsyncSession, *, remote_id: str, title: str, category: str | None, url: str | None, content: str | None,
               modified_at: datetime | None = None, problem: str | None = None, file_name: str | None = None) -> str:  # fmt: skip
    """Store one asset: "new", "changed", "same" or "problem". ``content`` None keeps the text it had (the file didn't change)."""
    row = await session.scalar(select(SourceRecord).where(SourceRecord.origin == ORIGIN, SourceRecord.remote_id == remote_id))
    if row is None:
        row = SourceRecord(id=uuid.uuid4(), title=title[:200] or "Data room item", kind=kind_for(category), audience=["everyone"], mode="lookup",
                           origin=ORIGIN, remote_id=remote_id[:128], url=url, content="", status="ready")  # fmt: skip
        session.add(row)
        outcome = "new"
    else:
        outcome = "same"
        row.title, row.kind, row.url = title[:200] or row.title, kind_for(category), url
    if file_name:
        row.file_name = file_name[:255]
    if problem:
        row.status, row.error = "error", problem[:500]
        outcome = "problem"
    else:
        if content is not None and await _set_content(session, row, content[:MAX_CHARS]) and outcome == "same":
            outcome = "changed"
        row.status, row.error = "ready", None
    row.remote_modified_at = modified_at or row.remote_modified_at
    row.synced_at = row.updated_at = _now()
    await session.flush()
    return outcome


async def drop_missing(session: AsyncSession, keep_ids: set[str]) -> int:
    """Remove the assets whose row or file is no longer in the Data room."""
    gone = [row.id for row in (await existing(session)).values() if (row.remote_id or "") not in keep_ids]
    if gone:
        await session.execute(delete(ChunkRecord).where(ChunkRecord.source_id.in_(gone)))
        await session.execute(delete(SourceRecord).where(SourceRecord.id.in_(gone)))
    return len(gone)


class DataRoomProblem(BaseModel):
    title: str
    error: str
    url: str | None


class DataRoomKnowledge(BaseModel):
    """What Zippy has read from the Data room."""

    assets: int = Field(description="Decks, docs, videos and other assets Zippy knows about.")
    files_read: int = Field(description="Of them, files whose text Zippy has read.")
    words: int
    synced_at: UtcDatetime | None
    problems: list[DataRoomProblem]


async def status(session: AsyncSession) -> DataRoomKnowledge:
    rows = list((await existing(session)).values())
    ready = [r for r in rows if r.status == "ready"]
    synced = max((r.synced_at for r in rows if r.synced_at), default=None)
    return DataRoomKnowledge(
        assets=len(ready), files_read=sum(1 for r in ready if (r.remote_id or "").startswith("file:")),
        words=sum(text.words(r.content) for r in ready), synced_at=synced,
        problems=[DataRoomProblem(title=r.title, error=r.error or "", url=r.url) for r in rows if r.status == "error"][:20],
    )  # fmt: skip
