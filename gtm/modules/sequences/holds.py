"""Which accounts a rep has put on hold (outreach/holds.py), as the sequence rules read them. Kept apart so the rules don't import the outreach screens."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach.pause_models import AccountHoldRecord
from gtm.modules.outreach.vocabulary import PAUSE_REASONS

_h = AccountHoldRecord


def in_force(today: date):
    """Not resumed, not sent back, and the resume date hasn't come."""
    return (_h.resumed_at.is_(None), _h.review_status.is_distinct_from("sent_back"), or_(_h.resume_on.is_(None), _h.resume_on > today))


async def active(session: AsyncSession, company_ids: set[uuid.UUID | None], today: date) -> dict[tuple[uuid.UUID, uuid.UUID], AccountHoldRecord]:
    """Each rep's holds in force on these accounts, by (account, rep)."""
    ids = {one for one in company_ids if one is not None}
    if not ids:
        return {}
    return {(row.company_id, row.rep_user_id): row for row in (await session.scalars(select(_h).where(_h.company_id.in_(ids), *in_force(today)))).all()}


def on(held: dict[tuple[uuid.UUID, uuid.UUID], AccountHoldRecord], company_id: uuid.UUID | None) -> AccountHoldRecord | None:
    """A hold on this account, whichever rep placed it: an account on hold is held for everyone who works it (Rakesh, 10 Nov 2026)."""
    return next((hold for (company, _rep), hold in held.items() if company == company_id), None)


def words(hold: AccountHoldRecord, account: str | None = None, *, rep: uuid.UUID | None = None) -> str:
    until = f" until {hold.resume_on:%d %b}" if hold.resume_on else ""
    name, why = account or "This account", PAUSE_REASONS.get(hold.reason, hold.reason)
    if rep is not None and hold.rep_user_id != rep:
        return f"{name} is on hold{until}: {why}. The rep who put it on hold, or an admin, resumes it."
    return f"{name} is on hold for you{until}: {why}. Resume it on Review & send to add people."
