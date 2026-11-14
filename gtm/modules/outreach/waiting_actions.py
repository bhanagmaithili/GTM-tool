"""What a rep does with a person who hasn't started: End campaign, or Keep waiting (Rakesh, 14 Nov 2026). Only a rep's own click: nothing here runs by itself, and nothing ends anyone for them."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import waiting
from gtm.modules.outreach.models import WaitingAckRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable

MAX_AT_ONCE = 200
_e = EnrollmentRecord


class WaitingItem(BaseModel):
    enrollment_id: uuid.UUID
    key: str = Field(max_length=80, description="The reason as the page showed it. If it reads differently now, nothing is done for this person.")


class WaitingItems(BaseModel):
    items: list[WaitingItem] = Field(min_length=1, max_length=MAX_AT_ONCE)


class WaitingResult(BaseModel):
    done: int = Field(description="How many were ended, or kept waiting.")
    skipped: int = Field(description="Left alone: not this rep's, no longer waiting to start, or the reason had changed since the page was read.")


async def _current(session: AsyncSession, actor: Actor, items: list[WaitingItem], now: datetime) -> list[EnrollmentRecord]:
    """The enrollments among these that are the actor's (or any, for an admin), still waiting to start, and whose reason still reads as the page said."""
    wanted = {item.enrollment_id: item.key for item in items}
    rows = (await session.execute(
        select(_e, AccountRecord.name, ProspectRecord.company_id, SequenceRecord.status, SequenceRecord.name)
        .join(ProspectRecord, ProspectRecord.id == _e.contact_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .where(_e.id.in_(list(wanted)), _e.status == "queued")
    )).all()  # fmt: skip
    mine = [row for row in rows if actor.is_admin or row[0].sender_id == actor.user_id]
    why = await waiting.classified(session, now, [(e.id, account, company, status, name, e.start_after, e.start_reason, e.enrolled_at, e.enrolled_by) for e, account, company, status, name in mine])
    return [row[0] for row in mine if row[0].id in why and waiting.key_of(*why[row[0].id]) == wanted[row[0].id]]


def _not_viewing_as(actor: Actor) -> None:
    if actor.impersonated_by:
        raise Unprocessable("You're viewing as someone else; switch back to end or keep these.")


async def end(session: AsyncSession, actor: Actor, body: WaitingItems, now: datetime) -> WaitingResult:
    """End these campaigns, as the rep's own click. Only those still reading as the page showed are ended."""
    _not_viewing_as(actor)
    if len({item.enrollment_id for item in body.items}) != len(body.items):
        raise Unprocessable("Each person can be in the list once.")
    ending = await _current(session, actor, body.items, now)
    for enrollment in ending:
        await engine.end(session, enrollment, "removed", now=now)
    await session.commit()
    return WaitingResult(done=len(ending), skipped=len(body.items) - len(ending))


async def keep(session: AsyncSession, actor: Actor, body: WaitingItems, now: datetime) -> WaitingResult:
    """Hide these lines until their reason changes."""
    _not_viewing_as(actor)
    keeping = await _current(session, actor, body.items, now)
    keys = {item.enrollment_id: item.key for item in body.items}
    for enrollment in keeping:
        row = await session.get(WaitingAckRecord, enrollment.id)
        if row is None:
            session.add(WaitingAckRecord(enrollment_id=enrollment.id, rep_user_id=actor.user_id, reason_key=keys[enrollment.id], created_at=now))
        else:
            row.rep_user_id, row.reason_key, row.created_at = actor.user_id, keys[enrollment.id], now
    await session.commit()
    return WaitingResult(done=len(keeping), skipped=len(body.items) - len(keeping))
