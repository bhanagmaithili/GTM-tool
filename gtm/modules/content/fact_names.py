"""The readable name of each approved fact a draft cites, for the Preview: a case study's Results "Source" cells hold the agent's source tags (S:fact:<id>), which mean nothing to a reader.

Read-only and display-only: the draft text is never changed. A fact reaches the page in the Studio form an agent was given, so an anonymised fact never shows its customer's name here either. The piece detail is Marketing only."""
from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts import service as facts
from gtm.modules.client_facts.models import ClientFactRecord as Fact

UUID_TEXT = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
MAX_IDS = 60  # a draft cites a handful; never look up more than this
MAX_LEN = 140  # a name, not the whole wording


def ids_in(body: str | None) -> list[uuid.UUID]:
    """Every id written in the draft, once each, in the order it first appears."""
    found: list[uuid.UUID] = []
    for raw in UUID_TEXT.findall(body or ""):
        fact_id = uuid.UUID(raw)
        if fact_id not in found:
            found.append(fact_id)
        if len(found) >= MAX_IDS:
            break
    return found


def short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_LEN else text[: MAX_LEN - 1].rstrip() + "…"


async def names(session: AsyncSession, body: str | None) -> dict[str, str]:
    """{fact id: what the fact says}, for the ids the draft mentions that are facts. An id that is not a fact is left out (the Preview then says "Approved fact")."""
    ids = ids_in(body)
    if not ids:
        return {}
    rows = list((await session.scalars(select(Fact).where(Fact.id.in_(ids)))).all())
    out: dict[str, str] = {}
    for fact in await facts.studio_facts(session, rows, confirmed_only=False):
        text = fact.claim + (f" ({fact.value})" if fact.value else "")
        if text.strip():
            out[str(fact.id)] = short(text)
    return out
