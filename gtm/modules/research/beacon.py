"""What the research knows about Beacon: the admins' description (Settings → Zippy), the team's standing playbook,
and the library passages that match what's being researched, each library document a source a brief can cite."""
from __future__ import annotations

from sqlalchemy import Boolean, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.assistant.prompt import DEFAULT_CONTEXT
from gtm.modules.assistant.service import limits
from gtm.modules.knowledge.retrieval import search, standing_brief
from gtm.modules.research.sources import Registry, Source
from gtm.platform.auth import Actor

PASSAGE = 900  # characters of each library passage
_cards = table("battlecards", column("id", UUID), column("category", String), column("title", String), column("trigger", Text),
               column("response", Text), column("competitor", String), column("is_active", Boolean))  # fmt: skip


async def about(session: AsyncSession) -> str:
    """The admins' description of Beacon, or the built-in one."""
    _, company = await limits(session)
    return (company or "").strip() or DEFAULT_CONTEXT


async def library(session: AsyncSession, actor: Actor, queries: list[str], registry: Registry, limit: int = 8) -> str:
    """The team's standing playbook, then the library passages that best match the queries, keyed for citing."""
    parts: list[str] = []
    playbook = await standing_brief(session, actor)
    if playbook:
        parts.append(f"The team's playbook (always in mind)\n{playbook.strip()}")
    seen: set[tuple[str, str | None]] = set()
    passages: list[str] = []
    for query in queries:
        for hit in await search(session, actor, query, limit=4):
            if (str(hit.source_id), hit.heading) in seen or len(passages) >= limit:
                continue
            seen.add((str(hit.source_id), hit.heading))
            key = f"knowledge:{hit.source_id}"
            registry.add(Source(key, "knowledge", hit.title, hit.url, ref={"type": "knowledge", "id": str(hit.source_id)}))
            text = " ".join(hit.text.split())
            passages.append(f"[{key}] {hit.title}{f' — {hit.heading}' if hit.heading else ''}\n{text[:PASSAGE]}")
    if passages:
        parts.append("From Beacon's knowledge library (cite by the key in brackets)\n" + "\n\n".join(passages))
    return "\n\n".join(parts)


async def battlecards(session: AsyncSession, registry: Registry, mentions: list[str], limit: int = 6) -> str:
    """The team's battlecards (the classic ``battlecards`` table), the ones naming a competitor in ``mentions`` first."""
    rows = (await session.execute(select(_cards).where(_cards.c.is_active.is_not(False)).limit(60))).all()
    wanted = [m.lower() for m in mentions if m]
    rows = sorted(rows, key=lambda r: not any(w in f"{r.competitor or ''} {r.title or ''}".lower() for w in wanted))[:limit]
    lines = []
    for row in rows:
        key = f"knowledge:battlecard:{row.id}"
        registry.add(Source(key, "knowledge", f"Battlecard: {row.title or row.competitor or row.category}"))
        lines.append(f"[{key}] {row.title or row.category}{f' (vs {row.competitor})' if row.competitor else ''}\nWhen: {' '.join(str(row.trigger or '').split())[:300]}\n"
                     f"Say: {' '.join(str(row.response or '').split())[:PASSAGE]}")  # fmt: skip
    return ("The team's battlecards (cite by the key in brackets)\n" + "\n\n".join(lines)) if lines else ""
