"""Holding an account when nothing is running there (Rakesh, 6 Nov 2026, Jacob's request). Pause account used to refuse with "No running campaign there that you can
pause". Now it holds the account for that rep: nobody is added to a campaign of theirs, no draft is written for them and nothing queued starts, until the resume
date or until they resume. It's their own decision, so no override lifts it, and Annie reviews it like any pause (a send back lifts it).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.partner_only import in_this_workspace
from gtm.modules.outreach.pause_models import AccountHoldRecord
from gtm.modules.outreach.schemas import PauseBody
from gtm.modules.sequences.holds import active, in_force, words  # noqa: F401  (words is read through here too)
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound

_h = AccountHoldRecord


async def place(session: AsyncSession, actor: Actor, company_id: uuid.UUID, body: PauseBody, now: datetime, *, review: str, batch_id: uuid.UUID) -> AccountHoldRecord | None:
    """A hold on this account for everyone who works it, or None when one is already in force (whoever placed it)."""
    if await active(session, {company_id}, now.date()):
        return None
    hold = _h(id=uuid.uuid4(), company_id=company_id, rep_user_id=actor.user_id, reason=body.reason, comment=body.comment.strip(), resume_on=body.resume_on, created_at=now, batch_id=batch_id, review_status=review)
    if review == "approved":
        hold.reviewed_by, hold.reviewed_at, hold.review_note = actor.user_id, now, "Approved by themselves."
    session.add(hold)
    return hold


async def open_for(session: AsyncSession, rep_id: uuid.UUID, today: date) -> list[tuple[AccountHoldRecord, str]]:
    """A rep's holds in force, with the account's name. A hold has no workspace of its own, so it shows where its account is worked: an account both workspaces work shows in both."""
    rows = (await session.execute(select(_h, AccountRecord.name).join(AccountRecord, AccountRecord.id == _h.company_id).where(_h.rep_user_id == rep_id, in_this_workspace(_h.company_id), *in_force(today)).order_by(_h.created_at.desc()))).all()
    return [(hold, name) for hold, name in rows]


async def resume(session: AsyncSession, actor: Actor, hold_id: uuid.UUID, comment: str, now: datetime) -> None:
    hold = await session.get(_h, hold_id, with_for_update=True)
    if hold is None or hold.resumed_at is not None:
        raise NotFound("That account isn't on hold any more.")
    if not (actor.is_admin or actor.user_id == hold.rep_user_id):
        raise Forbidden("Only the rep who put it on hold, or an admin, can resume it.")
    hold.resumed_at, hold.resumed_by, hold.resume_comment = now, actor.user_id, comment.strip()
    if hold.review_status == "pending":
        hold.review_status = "withdrawn"  # They took it back before Annie looked.
    await session.commit()
