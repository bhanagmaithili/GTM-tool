"""Replies before a meeting (spec 33.2): what the agent read in them, and what happens next. Anything needing a calendar waits for the worker."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import singles, store, tell
from gtm.modules.dealcycle.models import DealDraftRecord, DealStateRecord, MeetingStateRecord
from gtm.modules.dealcycle.vocabulary import BELL_NUDGE, BRIEF_REFRESH, OPEN_DRAFTS, SENT
from gtm.modules.deals.models import DealContactRecord, DealRecord
from gtm.modules.prospects.models import ProspectRecord

_d = DealDraftRecord
THANKS_KEY = "deal.thanks_answers"
SOURCE = "deal_cycle"


async def _mark_replied(session: AsyncSession, deal: DealRecord, reply: dict[str, Any], now: datetime) -> None:
    """For how each prompt version did (spec 33.9): the last thing we sent on this deal got an answer."""
    last = await session.scalar(select(_d).where(_d.deal_id == deal.id, _d.status == SENT, _d.replied_at.is_(None)).order_by(_d.sent_at.desc()).limit(1))
    if last is None:
        return
    last.replied_at, last.positive_reply = now, bool(reply.get("positive")) if reply.get("positive") is not None else None
    if reply.get("meeting_booked"):
        last.meeting_booked_at = now


async def _add_contact(session: AsyncSession, deal: DealRecord, person: dict[str, Any], now: datetime) -> uuid.UUID | None:
    """Someone new on the thread or the invite. An address we know isn't created twice (spec 31.5)."""
    email = str(person.get("email") or "").strip().lower()
    if "@" not in email or deal.company_id is None:
        return None
    found = await session.scalar(select(ProspectRecord).where(ProspectRecord.email == email).limit(1))
    if found is None:
        name = str(person.get("name") or email.split("@")[0].replace(".", " ").title()).strip()
        first, _, last = name.partition(" ")
        found = ProspectRecord(id=uuid.uuid4(), company_id=deal.company_id, first_name=first, last_name=last, title=person.get("title"), email=email, source=SOURCE, created_at=now, updated_at=now)
        session.add(found)
        await session.flush()
    if not await session.get(DealContactRecord, (deal.id, found.id)):
        session.add(DealContactRecord(deal_id=deal.id, contact_id=found.id, added_at=now))
    return found.id


async def add_attendees(session: AsyncSession, deal: DealRecord, people: Any, now: datetime) -> int:
    added = 0
    for person in people if isinstance(people, list) else []:
        if isinstance(person, dict) and await _add_contact(session, deal, person, now):
            added += 1
    return added


def _on_day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


async def handle(session: AsyncSession, deal: DealRecord, state: DealStateRecord, meeting: MeetingStateRecord | None, reply: dict[str, Any], now: datetime) -> None:
    await _mark_replied(session, deal, reply, now)
    kind = reply.get("kind")
    meeting_id = str(meeting.meeting_id) if meeting is not None else None
    if kind == "answered":
        answers = [item for item in reply.get("answers") or [] if isinstance(item, dict)]
        state.answers = [*(state.answers or []), *answers]
        if meeting is not None:
            meeting.answered_at = now
        if not await session.scalar(select(_d.id).where(_d.deal_id == deal.id, _d.prompt_key == THANKS_KEY, _d.status.in_(OPEN_DRAFTS)).limit(1)):
            await singles.queue(session, deal, THANKS_KEY, now, extra={"meeting_id": meeting_id, "to": reply.get("from") and [reply["from"]] or []})
    elif kind == "reschedule":
        state.pending_calendar = [*(state.pending_calendar or []), {"kind": "reschedule", "meeting_id": meeting_id, "proposed": [str(item) for item in reply.get("proposed_slots") or []]}]
    elif kind == "cancelled":
        state.pending_calendar = [*(state.pending_calendar or []), {"kind": "cancelled", "meeting_id": meeting_id}]
        await tell.nudge(session, deal.assigned_to_id, BELL_NUDGE, f"They've cancelled: {deal.name}", "New times are being drafted on Review & send.", deal, now, dedupe=f"cancelled:{deal.id}:{meeting_id}")
    elif kind == "colleagues":
        if await add_attendees(session, deal, reply.get("new_attendees"), now):
            await store.queue_run(session, deal, BRIEF_REFRESH, now, meeting_id=meeting.meeting_id if meeting is not None else None)
    elif kind == "out_of_office":
        back = _on_day(reply.get("return_date"))
        if meeting is not None and back is not None:
            meeting.out_of_office_until = back
            if back > meeting.scheduled_at.date():
                await tell.nudge(session, deal.assigned_to_id, BELL_NUDGE, f"Out of office past the meeting: {deal.name}", f"They're back on {back.isoformat()}, after the meeting's date.", deal, now, dedupe=f"ooo:{deal.id}:{meeting_id}")
