"""Why people in a rep's campaigns haven't started, one reason each, so "Waiting for room" only ever means room; and what the room comes to."""
from __future__ import annotations

import math
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import capacity, fit_hold, inbox_limits
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.waiting_schemas import WaitingHeld, WaitingSummary
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, INBOX_DISCONNECTED, INBOX_WARMING
from gtm.modules.sequences import holds as account_holds
from gtm.modules.sequences.vocabulary import outreach_settings

SETTING_LINK = "/settings/inboxes"


async def inbox_trouble(session: AsyncSession, rep: uuid.UUID, conf: dict[str, Any], now: datetime) -> str:
    """Why none of the rep's inboxes can send today, in words."""
    outreach = outreach_settings(conf)
    inboxes = (await session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep))).all()
    if not inboxes:
        return "no outreach inbox is connected"
    parts = []
    for inbox in inboxes:
        if inbox.status == INBOX_DISCONNECTED:
            parts.append(f"{inbox.email} is disconnected")
        elif inbox.status == INBOX_WARMING or now < inbox_limits.ready_from(inbox):
            parts.append(f"{inbox.email} is warming up until {inbox_limits.ready_from(inbox):%d %b}")
        elif inbox.status != INBOX_ACTIVE:
            parts.append(f"{inbox.email} is paused")
    return "; ".join(parts) or "none of them has room today"


def one_reason(*, fit_note: str | None, hold: Any, sequence_live: bool, sequence_name: str | None, start_after: datetime | None, account: str | None, now: datetime) -> str | None:
    """The reason this person isn't just waiting for room, or None when room is all it's waiting for."""
    if fit_note is not None:
        return fit_hold.reason(fit_note)
    if hold is not None:
        return account_holds.words(hold, account)
    if not sequence_live:
        return f"The campaign{f' {sequence_name}' if sequence_name else ''} isn't live, so nobody starts in it until it's set live."
    if start_after is not None and start_after > now:
        return f"Starts on {start_after:%d %b}."
    return None


def no_longer_holding(count: int) -> str:
    """The sentence about overdue follow-ups that stopped holding room, or nothing when there are none."""
    if not count:
        return ""
    return f" {count:,} overdue {'follow-up no longer holds' if count == 1 else 'follow-ups no longer hold'} room."


async def summarise(session: AsyncSession, rep: uuid.UUID, conf: dict[str, Any], now: datetime, waiting: int) -> WaitingSummary | None:
    """What a rep's room comes to, and how long the people waiting for it take to clear at this pace."""
    if not waiting:
        return None
    per_day, followups, started, limit, lapsed = await capacity.day_numbers(session, rep, conf, now)
    new_a_day = max(per_day - followups, 0)
    if isinstance(limit, int):
        new_a_day = min(new_a_day, limit)
    days = math.ceil(waiting / new_a_day) if new_a_day else None
    people = f"{waiting:,} {'person' if waiting == 1 else 'people'} waiting for room.{no_longer_holding(lapsed)}"
    if per_day <= 0:
        note = f"{people} None of your inboxes can send today ({await inbox_trouble(session, rep, conf, now)}), so nobody starts until one can."
    elif new_a_day <= 0:
        note = f"{people} Your inboxes send {per_day:,} a day and the follow-ups due take all of it, so new people start again as those clear."
    else:
        capped = f", and your workspace starts at most {limit:,} new people a day" if isinstance(limit, int) and limit <= max(per_day - followups, 0) else ""
        note = (f"{people} Your inboxes send {per_day:,} a day; follow-ups due take {followups:,} of that, so about {new_a_day:,} new {'person starts' if new_a_day == 1 else 'people start'} a day{capped}. "
                f"At this pace the last one starts in about {days:,} {'day' if days == 1 else 'days'}.")
    return WaitingSummary(note=note, per_day=per_day, follow_ups=followups, new_a_day=new_a_day, days_to_clear=days, no_longer_holding=lapsed, link=SETTING_LINK, link_label="Change an inbox's cap or warm-up date")


async def split(session: AsyncSession, rep: uuid.UUID, conf: dict[str, Any], now: datetime, queued: list[Any]) -> tuple[int, list[WaitingHeld], WaitingSummary | None]:
    """(people waiting for room only, those waiting for something else with the reason, the rep's summary). `queued` rows: enrollment id, person, account name, company id, sequence status and name, start_after."""
    notes = await fit_hold.notes_for(session, [row[0] for row in queued])
    holds = await account_holds.active(session, {row[3] for row in queued}, now.date())
    held, room = [], 0
    for enrollment_id, person, account, company_id, status, sequence_name, start_after in queued:
        why = one_reason(fit_note=notes.get(enrollment_id), hold=account_holds.on(holds, company_id), sequence_live=status == "active", sequence_name=sequence_name, start_after=start_after, account=account, now=now)
        if why is None:
            room += 1
        else:
            held.append(WaitingHeld(contact_id=person.id, name=person.name, account=account, note=why))
    return room, held, await summarise(session, rep, conf, now, room)
