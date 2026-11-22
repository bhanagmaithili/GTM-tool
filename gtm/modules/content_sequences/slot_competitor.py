"""The rival a comparison page is about, and the public research about them, as a slot's brief carries them (run.brief["competitor"] and ["competitor_notes"]). A comparison slot has no piece when its draft is asked for, so the piece's own competitor and Research notes cannot be the only place: the piece's win when it has them, else the brief's. Nothing here sends or calls Studio."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import competitor, research_notes
from gtm.modules.content.models import ContentPieceRecord as Piece


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def of_brief(run: Any) -> tuple[str | None, str | None]:
    """(competitor, notes) typed in the slot's brief."""
    brief = getattr(run, "brief", None)
    brief = brief if isinstance(brief, dict) else {}
    return _text(brief.get("competitor")), _text(brief.get("competitor_notes"))


async def rival(session: AsyncSession, run: Any, piece: Piece | None) -> str | None:
    named = (await competitor.values(session, [piece])).get(piece.id) if piece is not None else None
    return named or of_brief(run)[0]


async def notes(session: AsyncSession, run: Any, piece: Piece | None) -> str | None:
    found = (await research_notes.values(session, [piece])).get(piece.id) if piece is not None else None
    return found or of_brief(run)[1]


def applies(kind_or_channel: str | None) -> bool:
    """A comparison page (its piece kind, or a channel named for it): the only kind that asks for a rival and research about them."""
    return "comparison" in (kind_or_channel or "").lower()


