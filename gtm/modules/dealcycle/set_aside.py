"""Ignore or snooze a card on the Deal cycle tab (Rakesh, 10 Nov 2026).

Ignore asks for a reason and takes the card off for good (it is skipped, as Skip always did, with the reason kept). Snooze takes it off until a day
the rep picks, with a remark if they want one: nothing is written to the card but the day, so it is back on its own when the day comes, and its
reminder clock starts again then. Both are the rep's own call on a card they can act on.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import drafts, ignored, ladder
from gtm.modules.dealcycle.models import DealDocumentRecord, DealDraftRecord
from gtm.modules.dealcycle.vocabulary import DOC_READY, ITEM_DRAFT, OPEN_DRAFTS
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.types import UtcDatetime


class IgnoreBody(BaseModel):
    reason: str = Field(max_length=2000, description="Why it is being ignored. Required.")


class SnoozeBody(BaseModel):
    until: UtcDatetime = Field(description="The card is back on the tab at this time.")
    note: str | None = Field(None, max_length=2000, description="Optional remark.")


def awake(model: type[DealDraftRecord] | type[DealDocumentRecord], now: datetime):
    """In SQL: not snoozed, or the snooze is over."""
    return or_(model.snoozed_until.is_(None), model.snoozed_until <= now)


def _reason(body: IgnoreBody) -> str:
    reason = body.reason.strip()
    if not reason:
        raise Unprocessable("Say why you are ignoring it.")
    return reason


def _day(until: datetime, now: datetime) -> datetime:
    when = until.replace(tzinfo=None) if until.tzinfo else until
    if when <= now:
        raise Unprocessable("Pick a day in the future.")
    return when


async def ignore_draft(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, body: IgnoreBody, now: datetime) -> None:
    reason = _reason(body)
    row = await drafts.skip(session, actor, draft_id, now)
    row.ignore_reason, row.ignored_by_id, row.ignored_at, row.snoozed_until, row.snooze_note = reason, actor.user_id, now, None, None
    await ignored.audit(session, row.deal_id, ignored.IGNORED, actor, f"{actor.name} ignored “{row.subject or row.prompt_key}”: {reason}", now, row.id)
    await session.commit()


async def ignore_document(session: AsyncSession, actor: Actor, document_id: uuid.UUID, body: IgnoreBody, now: datetime) -> None:
    reason = _reason(body)
    row = await drafts.skip_document(session, actor, document_id, now)
    row.ignore_reason, row.ignored_by_id, row.ignored_at, row.snoozed_until, row.snooze_note = reason, actor.user_id, now, None, None
    await ignored.audit(session, row.deal_id, ignored.IGNORED, actor, f"{actor.name} ignored “{row.title or row.prompt_key}”: {reason}", now, row.id)
    await session.commit()


async def snooze_draft(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, body: SnoozeBody, now: datetime) -> None:
    when = _day(body.until, now)
    row, _ = await drafts._draft(session, actor, draft_id)
    if row.status not in OPEN_DRAFTS:
        raise Conflict("Only a draft that is waiting can be snoozed.")
    row.snoozed_until, row.snooze_note = when, (body.note or "").strip() or None
    await ladder.touch(session, ITEM_DRAFT, str(row.id), when)  # Its reminders count from the day it comes back.
    await session.commit()


async def snooze_document(session: AsyncSession, actor: Actor, document_id: uuid.UUID, body: SnoozeBody, now: datetime) -> None:
    when = _day(body.until, now)
    row, _ = await drafts._document(session, actor, document_id)
    if row.status != DOC_READY:
        raise Conflict("Only a document that is ready can be snoozed.")
    row.snoozed_until, row.snooze_note = when, (body.note or "").strip() or None
    await ladder.touch(session, ITEM_DRAFT, str(row.id), when)
    await session.commit()
