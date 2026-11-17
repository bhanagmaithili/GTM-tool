"""Comparison pages: the author names the competitor before the page is sent for review (Row 2, Channel 2).

The name lives where the Framer tool-publish reads it: the piece's tool-publish details, key ``competitor`` (content_tool_publishes.details), so there is one value and no schema change.

Off by default (a switch in the Marketing settings map, no migration): switched off, a comparison page is sent for review exactly as before. On, Send for review is refused with a plain message
until the piece has a competitor. Nothing is sent or posted either way."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish_framer_channels import COMPARISON
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Unprocessable

KEY = "content_comparison_needs_competitor"
KINDS = ("comparison_page",)
DETAIL, SLOT = "competitor", COMPARISON.slot  # the details key and the Framer slot (marketing.framer_comparison) Pipeline reads; one source, imported from its channels file
MESSAGE = "Name the competitor this page compares us with before you send it for review."


async def switch_on(session: AsyncSession) -> bool:
    return bool((((await load_settings(session)).event_sweeps or {}).get(KEY) or {}).get("on"))


async def set_on(session: AsyncSession, on: bool) -> None:
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: {"on": on}}


def tidy(value: str | None) -> str | None:
    """The competitor as typed: trimmed, one line, empty means none."""
    return " ".join((value or "").split())[:120] or None


async def values(session: AsyncSession, pieces: list[Piece]) -> dict[uuid.UUID, str]:
    """The competitor of each comparison page in the list (the others, and pages with none named, are left out)."""
    ids = [p.id for p in pieces if p.kind in KINDS]
    if not ids:
        return {}
    rows = (await session.execute(select(Row.piece_id, Row.details).where(Row.piece_id.in_(ids)))).all()
    return {pid: str((details or {}).get(DETAIL)) for pid, details in rows if (details or {}).get(DETAIL)}


async def set_value(session: AsyncSession, piece: Piece, value: str | None, now: datetime) -> None:
    """Save (or clear) the competitor in the piece's tool-publish details, making the row if there is none. Only a comparison page has one."""
    value = tidy(value)
    row = await session.scalar(select(Row).where(Row.piece_id == piece.id))
    if row is None:
        if value is None or piece.kind not in KINDS:
            return
        row = Row(id=uuid.uuid4(), piece_id=piece.id, slot=SLOT, state="none", details={}, created_at=now, updated_at=now)
        session.add(row)
    kept = dict(row.details or {})
    if value is None:
        kept.pop(DETAIL, None)
    else:
        kept[DETAIL] = value
    row.details, row.updated_at = kept, now
    await session.flush()


async def need_before_review(session: AsyncSession, piece: Piece) -> None:
    if piece.kind in KINDS and piece.id not in await values(session, [piece]) and await switch_on(session):
        raise Unprocessable(MESSAGE)
