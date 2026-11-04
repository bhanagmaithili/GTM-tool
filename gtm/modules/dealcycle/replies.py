"""Replies before a meeting (spec 33.2): what the agent read in them, and what happens next. Anything needing a calendar waits for the worker."""
from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime
from email.utils import parseaddr
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import handover
from gtm.modules.dealcycle import contract, singles, store, tell
from gtm.modules.dealcycle.models import DealDraftRecord, DealStateRecord, MeetingStateRecord
from gtm.modules.dealcycle.vocabulary import BELL_NUDGE, BRIEF_REFRESH, OPEN_DRAFTS, SENT, UNLISTED_PROMPTS
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.stakeholders import add_stakeholder
from gtm.modules.dealcycle.payload import _activities as a
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.watchtower.matching import person_key
from gtm.platform import account_check
from gtm.platform.identity import UserRecord

_d = DealDraftRecord
THANKS_KEY = "deal.thanks_answers"
SOURCE = "deal_cycle"


async def _mark_replied(session: AsyncSession, deal: DealRecord, reply: dict[str, Any], now: datetime) -> None:
    """For how each prompt version did (spec 33.9): the last thing we sent on this deal got an answer."""
    last = await session.scalar(select(_d).where(_d.deal_id == deal.id, _d.status == SENT, _d.replied_at.is_(None)).order_by(_d.sent_at.desc()).limit(1))
    if last is None:
        return
    kind = reply.get("classification")
    last.replied_at, last.positive_reply = now, True if kind in contract.POSITIVE else False if kind == contract.DECLINE else None


async def _same_person_at_the_account(session: AsyncSession, deal: DealRecord, person: dict[str, Any]) -> ProspectRecord | None:
    """Someone can have two addresses. Their LinkedIn says it's them; failing that, the same full name at the same company does."""
    people = (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == deal.company_id))).all()
    key = person_key(str(person.get("linkedin_url") or person.get("linkedin") or "")) or None
    if key:
        for known in people:
            if person_key(known.linkedin_url) == key:
                return known
    name = " ".join(str(person.get("name") or "").lower().split())
    same_name = [known for known in people if name and " ".join(f"{known.first_name or ''} {known.last_name or ''}".lower().split()) == name]
    return same_name[0] if len(same_name) == 1 else None


async def _add_contact(session: AsyncSession, deal: DealRecord, person: dict[str, Any], now: datetime) -> uuid.UUID | None:
    """Someone new on the thread or the invite. An address or a person we know isn't created twice (spec 31.5). They are filed under the
    deal's account, and put on the deal, only when their address is the account's: a person from another company on the
    thread isn't made one of its people."""
    email = str(person.get("email") or "").strip().lower()
    if "@" not in email or deal.company_id is None:
        return None
    account = (await account_check.load(session, [deal.id]))[deal.id]
    found = await session.scalar(select(ProspectRecord).where(ProspectRecord.email == email).limit(1)) or await _same_person_at_the_account(session, deal, person)
    if found is None:
        if not account.person_belongs(email, deal.company_id):
            return None
        name = str(person.get("name") or email.split("@")[0].replace(".", " ").title()).strip()
        first, _, last = name.partition(" ")
        found = ProspectRecord(id=uuid.uuid4(), company_id=deal.company_id, first_name=first, last_name=last, title=person.get("title"), email=email, source=SOURCE, created_at=now, updated_at=now)
        session.add(found)
        await session.flush()
        # The account's owners are always its prospects' (Rakesh, 4 Nov).
        await handover.align_prospects(session, deal.company_id, now, only=[found.id])
    if not await add_stakeholder(session, deal.id, found.id, account=account, now=now):
        return None
    return found.id


async def add_attendees(session: AsyncSession, deal: DealRecord, people: Any, now: datetime) -> int:
    """Beacon's own people on a list aren't contacts."""
    ours = {email.lower() for email in (await session.scalars(select(UserRecord.email))).all()}
    added = 0
    for raw in people if isinstance(people, list) else []:
        person = {"email": raw} if isinstance(raw, str) else raw
        if isinstance(person, dict) and str(person.get("email") or "").strip().lower() not in ours and await _add_contact(session, deal, person, now):
            added += 1
    return added


def _on_day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _slots(value: Any) -> list[str]:
    found = [item.get("start") or item.get("when") if isinstance(item, dict) else item for item in value if item] if isinstance(value, list) else []
    return [str(item) for item in found if item]


async def _sender_of_last_reply(session: AsyncSession, deal_id: uuid.UUID) -> str | None:
    sender = await session.scalar(select(a.c.email_from).where(a.c.deal_id == deal_id, a.c.type == "email", a.c.source != SOURCE, a.c.email_from.is_not(None)).order_by(a.c.created_at.desc()).limit(1))
    return parseaddr(sender)[1].lower() or None if sender else None


async def _tell_the_ae(session: AsyncSession, deal: DealRecord, reply: dict[str, Any], now: datetime) -> None:
    """What the agent read in a reply that someone should act on. The same words aren't told twice."""
    alert = str(reply.get("ae_alert") or "").strip()
    if alert:
        digest = hashlib.sha256(alert.encode()).hexdigest()[:16]
        await tell.nudge(session, deal.assigned_to_id or deal.sdr_id, BELL_NUDGE, f"From their reply: {deal.name}", alert, deal, now, dedupe=f"ae_alert:{deal.id}:{digest}")


async def handle(session: AsyncSession, deal: DealRecord, state: DealStateRecord, meeting: MeetingStateRecord | None, reply: dict[str, Any], now: datetime) -> None:
    """What the run read in a reply (Studio's classification). Its own drafts are saved first, so a thank-you it wrote isn't asked for twice."""
    await _mark_replied(session, deal, reply, now)
    await _tell_the_ae(session, deal, reply, now)
    kind = reply.get("classification")
    meeting_id = str(meeting.meeting_id) if meeting is not None else None
    if kind == contract.ANSWERED:
        answers = [item if isinstance(item, dict) else {"answer": str(item)} for item in reply.get("answers") or [] if item]
        state.answers = contract.newest_answers([*(state.answers or []), *answers])
        if meeting is not None:
            meeting.answered_at = now
        # The run's own answer may be under either key, and they shouldn't get two thank-yous.
        if not await session.scalar(select(_d.id).where(_d.deal_id == deal.id, _d.prompt_key.in_((THANKS_KEY, *UNLISTED_PROMPTS)), _d.status.in_(OPEN_DRAFTS)).limit(1)):
            sender = await _sender_of_last_reply(session, deal.id)
            await singles.queue(session, deal, THANKS_KEY, now, extra={"meeting_id": meeting_id, "to": [sender] if sender else []})
    elif kind == contract.RESCHEDULE:
        state.pending_calendar = [*(state.pending_calendar or []), {"kind": "reschedule", "meeting_id": meeting_id, "proposed": _slots(reply.get("proposed_slots"))}]
    elif kind == contract.DECLINE:
        state.pending_calendar = [*(state.pending_calendar or []), {"kind": "cancelled", "meeting_id": meeting_id}]
        await tell.nudge(session, deal.assigned_to_id, BELL_NUDGE, f"They've cancelled: {deal.name}", "New times are being drafted on Review & send.", deal, now, dedupe=f"cancelled:{deal.id}:{meeting_id}")
    elif kind == contract.COLLEAGUES:
        if await add_attendees(session, deal, reply.get("new_attendees"), now):
            await store.queue_run(session, deal, BRIEF_REFRESH, now, meeting_id=meeting.meeting_id if meeting is not None else None)
    elif kind == contract.OUT_OF_OFFICE:
        back = _on_day(reply.get("return_date"))
        if meeting is not None and back is not None:
            meeting.out_of_office_until = back
            if back > meeting.scheduled_at.date():
                await tell.nudge(session, deal.assigned_to_id, BELL_NUDGE, f"Out of office past the meeting: {deal.name}", f"They're back on {back.isoformat()}, after the meeting's date.", deal, now, dedupe=f"ooo:{deal.id}:{meeting_id}")
