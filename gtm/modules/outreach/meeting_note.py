"""A note on a campaign card when someone else at the account has a meeting booked, or just missed one (Rakesh, 4 Nov 2026).

It's a note only: the rep can pause the campaign by hand until then. Nothing pauses, stops or waits by itself. Booked means
in the future and not cancelled, a no-show or moved. A no-show or a cancellation in the last week shows too, so the rep
knows. A meeting this same person is on gives no note. The accounts' meetings are read once for the whole page.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import JSON, Boolean, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.meetings.repo import internal_domains
from gtm.platform.domains import is_internal_address
from gtm.platform.types import UtcDatetime

_m = table(
    "meetings", column("id", UUID), column("company_id", UUID), column("scheduled_at"), column("status", String), column("is_internal", Boolean), column("attendees", JSON),
)  # fmt: skip
BOOKED = "scheduled"
MISSED = ("no_show", "cancelled")
LOOK_BACK = timedelta(days=7)


class MeetingNote(BaseModel):
    kind: Literal["booked", "no_show", "cancelled"]
    account: str
    with_name: str | None = Field(description="The person at the account it's with: their name, else their email.")
    at: UtcDatetime
    more: int = Field(0, description="How many more of the same kind there are.")


def _people(attendees: Any, internal: set[str]) -> list[tuple[str | None, str | None, str]]:
    """Their side of the invite: (contact id, email, what to call them)."""
    found = []
    for raw in attendees if isinstance(attendees, list) else []:
        if not isinstance(raw, dict):
            continue
        email = str(raw.get("email") or "").strip().lower() or None
        if email and is_internal_address(email, internal):
            continue
        name = str(raw.get("name") or "").strip() or email
        if name:
            found.append((str(raw.get("contact_id") or "") or None, email, name))
    return found


async def for_cards(session: AsyncSession, people: list[tuple[Any, Any]], now: datetime) -> dict[uuid.UUID, MeetingNote]:
    """By contact id: the note for each (contact, account) pair on the page, from one read of their accounts' meetings."""
    accounts = {account.id: account.name for _, account in people if account is not None}
    if not accounts:
        return {}
    upcoming = (func.coalesce(_m.c.status, BOOKED) == BOOKED) & (_m.c.scheduled_at >= now)
    missed = _m.c.status.in_(MISSED) & (_m.c.scheduled_at >= now - LOOK_BACK) & (_m.c.scheduled_at < now)
    rows = (await session.execute(
        select(_m).where(_m.c.company_id.in_(list(accounts)), _m.c.is_internal.is_not(True), or_(upcoming, missed)).order_by(_m.c.scheduled_at)
    )).all()  # fmt: skip
    if not rows:
        return {}
    internal = await internal_domains(session)
    notes: dict[uuid.UUID, MeetingNote] = {}
    for contact, account in people:
        if account is None:
            continue
        own_id, own_email = str(contact.id), (contact.email or "").strip().lower() or None
        booked: list[tuple[datetime, str]] = []
        missed: list[tuple[datetime, str, str]] = []
        for row in rows:
            if row.company_id != account.id:
                continue
            theirs = _people(row.attendees, internal)
            if not theirs or any(cid == own_id or (own_email and email == own_email) for cid, email, _ in theirs):
                continue
            if (row.status or BOOKED) == BOOKED:
                booked.append((row.scheduled_at, theirs[0][2]))
            else:
                missed.append((row.scheduled_at, theirs[0][2], row.status))
        if booked:
            at, name = booked[0]
            notes[contact.id] = MeetingNote(kind="booked", account=account.name, with_name=name, at=at, more=len(booked) - 1)
        elif missed:
            at, name, status = missed[-1]
            notes[contact.id] = MeetingNote(kind=status, account=account.name, with_name=name, at=at, more=len(missed) - 1)
    return notes
