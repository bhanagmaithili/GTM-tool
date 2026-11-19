"""Research notes: the public, recent sources an author pastes on an article or a comparison page for the content pipeline's drafter, which refuses to draft without research.

The text lives where the competitor does: the piece's tool-publish details (content_tool_publishes.details), key ``research_notes``, so there is no schema change. The Framer builders read only the keys they know,
so the notes never reach Framer. Nothing is sent or posted here; ``content_sequences.research_inputs`` turns the text into the pipeline's ``research`` (article) and ``competitor_research`` (comparison page)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish_framer_channels import ARTICLES, COMPARISON, PILLAR
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row

DETAIL = "research_notes"
SLOTS = {"article": ARTICLES.slot, "comparison_page": COMPARISON.slot}  # the Framer slot each kind's tool-publish row belongs to (the same row the competitor lives in)
KINDS = tuple(SLOTS)
MAX = 8000
SEO_OFF = "seo_evidence_off"  # the piece's details key when its author turned the search evidence off (default: on)
SEO_SLOTS = {**SLOTS, "page": PILLAR.slot}  # a pillar page has the switch too, though no research notes box


def tidy(value: str | None) -> str | None:
    """The notes as pasted: line breaks kept, each line trimmed, blank runs collapsed to one blank line; empty means none."""
    lines = [line.strip() for line in (value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    text = "\n".join(lines)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip()[:MAX] or None


async def values(session: AsyncSession, pieces: list[Piece]) -> dict[uuid.UUID, str]:
    """The research notes of each article or comparison page in the list (the others, and pieces with none, are left out)."""
    ids = [p.id for p in pieces if p.kind in KINDS]
    if not ids:
        return {}
    rows = (await session.execute(select(Row.piece_id, Row.details).where(Row.piece_id.in_(ids)))).all()
    return {pid: str((details or {}).get(DETAIL)) for pid, details in rows if str((details or {}).get(DETAIL) or "").strip()}


async def set_value(session: AsyncSession, piece: Piece, value: str | None, now: datetime) -> None:
    """Save (or clear) the notes in the piece's tool-publish details, making the row if there is none. Only an article or a comparison page has them."""
    value = tidy(value)
    row = await session.scalar(select(Row).where(Row.piece_id == piece.id))
    if row is None:
        if value is None or piece.kind not in KINDS:
            return
        row = Row(id=uuid.uuid4(), piece_id=piece.id, slot=SLOTS[piece.kind], state="none", details={}, created_at=now, updated_at=now)
        session.add(row)
    kept = dict(row.details or {})
    if value is None:
        kept.pop(DETAIL, None)
    else:
        kept[DETAIL] = value
    row.details, row.updated_at = kept, now
    await session.flush()


async def evidence_off(session: AsyncSession, pieces: list[Piece]) -> set[uuid.UUID]:
    """The pieces whose author turned the search evidence off (every other piece gets it)."""
    ids = [p.id for p in pieces if p.kind in SEO_SLOTS]
    if not ids:
        return set()
    rows = (await session.execute(select(Row.piece_id, Row.details).where(Row.piece_id.in_(ids)))).all()
    return {pid for pid, details in rows if (details or {}).get(SEO_OFF)}


async def set_evidence(session: AsyncSession, piece: Piece, on: bool, now: datetime) -> None:
    """Turn the search evidence (what Search Console, the website checks and the AI answers audit say about the page) on or off for this piece's research. Kept in the same details row; nothing is sent."""
    if piece.kind not in SEO_SLOTS:
        return
    row = await session.scalar(select(Row).where(Row.piece_id == piece.id))
    if row is None:
        if on:
            return
        row = Row(id=uuid.uuid4(), piece_id=piece.id, slot=SEO_SLOTS[piece.kind], state="none", details={}, created_at=now, updated_at=now)
        session.add(row)
    kept = dict(row.details or {})
    if on:
        kept.pop(SEO_OFF, None)
    else:
        kept[SEO_OFF] = True
    row.details, row.updated_at = kept, now
    await session.flush()
