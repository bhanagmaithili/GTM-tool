"""Repurposing for the LinkedIn slots (company page, founder and leader posts): what Beacon published in the last two weeks (blogs, case studies, pages, newsletters), each with its link and up to two approved facts, and the active people, with the topics each has recorded (so a founder post can lean on the byline person's own topics, and a person with none can be given some).

READ ONLY: nothing is searched, drafted, spent or sent here, and no model is used. The slot's brief is filled on the screen from one click and saved the way any brief is. A fact about an anonymised customer is left out, so a draft can never name a customer who asked not to be named.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.author_voice.models import AuthorVoiceRecord
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.platform.identity import UserRecord

WINDOW_DAYS = 14
KINDS = ("article", "case_study", "page", "comparison_page", "newsletter")  # what can be turned into a post: not another post, a video or a listing
MAX_ITEMS = 20
MAX_FACTS = 2
MAX_PEOPLE = 300


class PublishedPiece(BaseModel):
    piece_id: uuid.UUID
    title: str
    kind: str
    url: str
    published_on: str = Field(description="The day it went live or was posted (YYYY-MM-DD).")
    facts: list[str] = Field(default_factory=list, description="Up to two approved facts it used, as the claim's own words.")


class VoicePerson(BaseModel):
    id: uuid.UUID
    name: str
    topics: list[str]


class Published(BaseModel):
    items: list[PublishedPiece]
    people: list[VoicePerson]
    window_days: int = WINDOW_DAYS


def _when(piece: Piece) -> datetime:
    return piece.posted_at or piece.publish_checked_at or piece.updated_at  # type: ignore[return-value]


async def _facts(session: AsyncSession, pieces: list[Piece]) -> dict[uuid.UUID, str]:
    wanted: set[uuid.UUID] = set()
    for p in pieces:
        for raw in (p.fact_ids or [])[:MAX_FACTS * 3]:
            try:
                wanted.add(uuid.UUID(str(raw)))
            except ValueError:
                continue
    if not wanted:
        return {}
    rows = (await session.execute(select(Fact.id, Fact.claim).where(Fact.id.in_(wanted), Fact.status == "approved", Fact.named.is_(True)))).all()
    return {r.id: " ".join(r.claim.split()) for r in rows}


async def find(session: AsyncSession, now: datetime) -> Published:
    cutoff = now - timedelta(days=WINDOW_DAYS)
    stamp = func.coalesce(Piece.posted_at, Piece.publish_checked_at, Piece.updated_at)
    pieces = list((await session.scalars(
        select(Piece).where(Piece.kind.in_(KINDS), or_(Piece.posted_at.is_not(None), Piece.publish_state == "live"), stamp >= cutoff).order_by(stamp.desc()).limit(MAX_ITEMS * 2)
    )).all())
    facts = await _facts(session, pieces)
    items: list[PublishedPiece] = []
    for p in pieces:
        url = p.live_url or p.posted_url or p.link  # a piece with no address has nothing to link back to
        if not url or not p.title:
            continue
        said: list[str] = []
        for raw in p.fact_ids or []:
            try:
                claim = facts.get(uuid.UUID(str(raw)))
            except ValueError:
                continue
            if claim and claim not in said:
                said.append(claim[:300])
        items.append(PublishedPiece(piece_id=p.id, title=p.title, kind=p.kind, url=url, published_on=_when(p).date().isoformat(), facts=said[:MAX_FACTS]))
    rows = (await session.execute(
        select(UserRecord.id, UserRecord.name, AuthorVoiceRecord.topics).outerjoin(AuthorVoiceRecord, AuthorVoiceRecord.user_id == UserRecord.id).where(UserRecord.is_active.is_(True)).order_by(UserRecord.name).limit(MAX_PEOPLE)
    )).all()
    people = sorted((VoicePerson(id=r.id, name=r.name, topics=[str(t) for t in r.topics or []]) for r in rows), key=lambda p: not p.topics)  # those with topics first (a stable sort keeps the names in order)
    return Published(items=items[:MAX_ITEMS], people=people)
