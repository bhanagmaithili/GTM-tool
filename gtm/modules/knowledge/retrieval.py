"""What Zippy reads: passages that match a question (Postgres full-text search) and the standing brief.

Both are scoped to whoever is asking: everyone's material plus their role's. A source whose last
fetch failed keeps the text it had, so it stays searchable until someone fixes or removes it.
"""
from __future__ import annotations

import re

from sqlalchemy import String, cast, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.knowledge.models import ChunkRecord, SourceRecord
from gtm.modules.knowledge.schemas import KnowledgeHit
from gtm.modules.knowledge.service import BRIEF_BUDGET, audiences
from gtm.modules.knowledge.vocabulary import ENTITY
from gtm.platform import picklists
from gtm.platform.auth import Actor

PER_SOURCE = 2  # passages from one document per search, so one long manual doesn't crowd out the rest
_TERM = re.compile(r"[\w$%+]+")


def _usable():
    return SourceRecord.status != "pending"


async def search(session: AsyncSession, actor: Actor, query: str, limit: int = 6) -> list[KnowledgeHit]:
    """The passages that best match the question's words (any of them, best match first)."""
    terms = " ".join(_TERM.findall(query or ""))[:300]
    if not terms:
        return []
    # plainto_tsquery joins the words with AND; a question rarely repeats a passage word for word, so match ANY.
    wanted = cast(func.replace(cast(func.plainto_tsquery("english", terms), String), "&", "|"), TSQUERY)
    rank = func.ts_rank_cd(ChunkRecord.search, wanted)
    rows = (await session.execute(
        select(ChunkRecord.source_id, ChunkRecord.heading, ChunkRecord.body, SourceRecord.title, SourceRecord.kind, SourceRecord.url,
               rank.label("score"))
        .join(SourceRecord, SourceRecord.id == ChunkRecord.source_id)
        .where(ChunkRecord.search.op("@@")(wanted), _usable(), SourceRecord.audience.overlap(sorted(audiences(actor))))
        .order_by(rank.desc(), ChunkRecord.seq)
        .limit(limit * 4)
    )).all()  # fmt: skip
    hits: list[KnowledgeHit] = []
    taken: dict[str, int] = {}
    for row in rows:
        key = str(row.source_id)
        if taken.get(key, 0) >= PER_SOURCE:
            continue
        taken[key] = taken.get(key, 0) + 1
        hits.append(KnowledgeHit(source_id=row.source_id, title=row.title, kind=row.kind, heading=row.heading, text=row.body,
                                 url=row.url, score=round(float(row.score), 4)))  # fmt: skip
        if len(hits) >= limit:
            break
    return hits


async def standing_brief(session: AsyncSession, actor: Actor) -> str | None:
    """The "always in mind" briefs this person's Zippy reads before every answer, most important kinds first, within the budget."""
    rows = (await session.execute(
        select(SourceRecord.title, SourceRecord.kind, SourceRecord.brief)
        .where(SourceRecord.mode == "always", _usable(), SourceRecord.brief.isnot(None), SourceRecord.audience.overlap(sorted(audiences(actor))))
    )).all()  # fmt: skip
    if not rows:
        return None
    kinds = await picklists.options(session, ENTITY, "kind")
    order = {option.value: index for index, option in enumerate(kinds)}
    labels = {option.value: option.label for option in kinds}
    parts: list[str] = []
    left_out: list[str] = []
    used = 0
    for row in sorted(rows, key=lambda r: (order.get(r.kind, len(order)), r.title.lower())):
        block = f"## {row.title} ({labels.get(row.kind, row.kind)})\n{row.brief.strip()}"
        if used + len(block) > BRIEF_BUDGET:
            left_out.append(row.title)
            continue
        parts.append(block)
        used += len(block) + 2
    if left_out:
        parts.append(f"Also in team knowledge, too long to keep in mind (search it when it's relevant): {'; '.join(left_out)}.")
    return "\n\n".join(parts) if parts else None
