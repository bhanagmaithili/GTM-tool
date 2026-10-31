"""Finding times that work for every Beacon attendee (spec 33.2, 33.3), and drafting from them. The worker runs this, as it has the Google access."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import String, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_workspace import GoogleError, Workspace
from gtm.modules.dealcycle import singles, tell, zones
from gtm.modules.dealcycle.models import DealDraftRecord, DealStateRecord
from gtm.modules.dealcycle.vocabulary import BELL_NUDGE, DRAFT, INVITE, SLOT_MINUTES, WATCH_TIMEZONE, WORKDAY_END, WORKDAY_START
from gtm.modules.deals.models import DealRecord
from gtm.modules.meetings.repo import meetings
from gtm.platform.identity import UserRecord

logger = logging.getLogger(__name__)
_meetings = table("meetings", column("id", UUID(as_uuid=True)), column("external_source", String), column("external_source_id", String))
MAX_ATTEMPTS = 5
SEARCH_DAYS = 10
OFFER = 3


def _naive_utc(value: str, zone: str = "UTC") -> datetime | None:
    """A time with no offset is on the clock of whoever said it."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=ZoneInfo(zone))).astimezone(timezone.utc).replace(tzinfo=None)


def is_free(busy: dict[str, list[tuple[datetime, datetime]]], start: datetime, end: datetime) -> bool:
    return not any(start < until and end > since for periods in busy.values() for since, until in periods)


def free_slots(busy: dict[str, list[tuple[datetime, datetime]]], after: datetime, *, minutes: int = SLOT_MINUTES, zone: str = WATCH_TIMEZONE, count: int = OFFER) -> list[datetime]:
    """The first few working-hours slots with everyone free, at most one a day, so there's a real choice."""
    tz = ZoneInfo(zone)
    start = after.replace(tzinfo=timezone.utc).astimezone(tz).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    found: list[datetime] = []
    days: set[Any] = set()
    limit = start + timedelta(days=SEARCH_DAYS)
    moment = start
    while moment < limit and len(found) < count:
        if moment.weekday() < 5 and WORKDAY_START <= moment.hour < WORKDAY_END and moment.date() not in days:
            begin = moment.astimezone(timezone.utc).replace(tzinfo=None)
            if is_free(busy, begin, begin + timedelta(minutes=minutes)):
                found.append(begin)
                days.add(moment.date())
        moment += timedelta(minutes=30)
    return found


async def _meeting_row(session: AsyncSession, meeting_id: Any) -> Any:
    if not meeting_id:
        return None
    return (await session.execute(select(meetings.c.id, meetings.c.title, meetings.c.attendees, meetings.c.scheduled_at, meetings.c.ends_at, meetings.c.time_zone, meetings.c.owner_user_id).where(meetings.c.id == uuid.UUID(str(meeting_id))))).first()


async def _beacon_people(session: AsyncSession, deal: DealRecord, row: Any) -> list[str]:
    ids = [value for value in (deal.assigned_to_id, deal.sdr_id, row.owner_user_id if row is not None else None) if value]
    emails = set((await session.scalars(select(UserRecord.email).where(UserRecord.id.in_(ids)))).all()) if ids else set()
    known = {email.lower() for email in (await session.scalars(select(UserRecord.email).where(UserRecord.is_active.is_(True)))).all()}
    for item in (row.attendees if row is not None and isinstance(row.attendees, list) else []):
        email = str(item.get("email") or "").lower() if isinstance(item, dict) else ""
        if email in known:
            emails.add(email)
    return sorted(email.lower() for email in emails)


def _their_emails(row: Any, ours: set[str]) -> list[str]:
    found = []
    for item in (row.attendees if row is not None and isinstance(row.attendees, list) else []):
        email = str(item.get("email") or "").strip().lower() if isinstance(item, dict) else ""
        if email and email not in ours:
            found.append(email)
    return found


async def _external_event_id(session: AsyncSession, meeting_id: Any) -> str | None:
    if not meeting_id:
        return None
    row = (await session.execute(select(_meetings.c.external_source, _meetings.c.external_source_id).where(_meetings.c.id == uuid.UUID(str(meeting_id))))).first()
    return row.external_source_id.removeprefix("gcal:") if row is not None and row.external_source == "google_calendar" and row.external_source_id else None


def _length_of(row: Any) -> int | None:
    """The invite says how long the meeting is."""
    if row is None or row.ends_at is None or row.scheduled_at is None or row.ends_at <= row.scheduled_at:
        return None
    return int((row.ends_at - row.scheduled_at).total_seconds() // 60)


def _invite_draft(deal: DealRecord, key: str, sender: uuid.UUID | None, why: str, title: str, begin: datetime, minutes: int, attendees: list[str], *, event_id: str | None, meeting_id: Any, zone: str, now: datetime) -> DealDraftRecord:
    end = begin + timedelta(minutes=minutes)
    invite = {"title": title, "start": begin.isoformat() + "Z", "end": end.isoformat() + "Z", "time_zone": zone, "attendees": attendees, "event_id": event_id}
    return DealDraftRecord(
        id=uuid.uuid4(), deal_id=deal.id, meeting_id=uuid.UUID(str(meeting_id)) if meeting_id else None, prompt_key=key, channel=INVITE, why=why, sender_id=sender, to_emails=attendees, cc_emails=[], subject=title,
        body=f"{'Moves the invite to' if event_id else 'Sends an invite for'} {zones.said_in(begin, zone)}, for {minutes} minutes.", invite=invite, status=DRAFT, attachments=[], ae_checklist=[], flags=[], created_at=now, updated_at=now,
    )  # fmt: skip


def _offered(options: list[datetime], zone: str) -> str:
    return "; ".join(zones.said_in(begin, zone) for begin in options)


async def _work(session: AsyncSession, google: Workspace, deal: DealRecord, item: dict[str, Any], now: datetime) -> None:
    row = await _meeting_row(session, item.get("meeting_id"))
    # A next meeting has no invite yet, so its people come from the one it followed unless the run named them.
    earlier = await _meeting_row(session, item.get("from_meeting"))
    people = await _beacon_people(session, deal, row or earlier)
    zone = await zones.prospect_zone(session, deal, (row or earlier).attendees if (row or earlier) is not None else None)
    user_id = deal.sdr_id or deal.assigned_to_id
    if user_id is None:
        return
    minutes = _length_of(row) or int(item.get("minutes") or SLOT_MINUTES)
    agreed = _naive_utc(str(item["after"]), zone) if item.get("after") else None
    after = max(now, agreed) if agreed else now
    busy = await google.free_busy(user_id, people, after, after + timedelta(days=SEARCH_DAYS + 1)) if people else {}
    meeting_id, kind = item.get("meeting_id"), item.get("kind")
    known = {email.lower() for email in (await session.scalars(select(UserRecord.email))).all()}
    theirs = _their_emails(row or (None if item.get("attendees") else earlier), known | set(people))
    attendees = list(dict.fromkeys([*theirs, *people, *item.get("attendees", [])]))
    title = (row.title if row is not None else None) or str(item.get("title") or deal.name)
    event_zone = zones.known_zone(row.time_zone if row is not None else None) or zone
    if kind == "reschedule":
        wanted = [begin for begin in (_naive_utc(value, zone) for value in item.get("proposed") or []) if begin is not None]
        works = next((begin for begin in wanted if is_free(busy, begin, begin + timedelta(minutes=minutes))), None)
        if works is not None:
            session.add(_invite_draft(deal, "deal.reschedule_confirm", user_id, "Pre-meeting: they proposed a time, and everyone at Beacon is free.", title, works, minutes, attendees, event_id=await _external_event_id(session, meeting_id), meeting_id=meeting_id, zone=event_zone, now=now))
            await singles.queue(session, deal, "deal.reschedule_confirm", now, instruction=f"Confirm {zones.said_in(works, zone)}. Say the updated invite is coming.", extra={"meeting_id": meeting_id, "to": theirs, "slots": [works.isoformat() + "Z"]})
            return
        options = free_slots(busy, after, minutes=minutes, zone=zone)
        await singles.queue(session, deal, "deal.reschedule_options", now, instruction=f"That time doesn't work on our side. Offer these, on their clock: {_offered(options, zone)}.", extra={"meeting_id": meeting_id, "to": theirs, "slots": [begin.isoformat() + "Z" for begin in options]})
    elif kind in ("cancelled", "no_show"):
        options = free_slots(busy, after, minutes=minutes, zone=zone)
        key = "deal.cancelled" if kind == "cancelled" else "deal.no_show"
        await singles.queue(session, deal, key, now, instruction=f"Offer these times, on their clock: {_offered(options, zone)}.", extra={"meeting_id": meeting_id, "to": theirs, "slots": [begin.isoformat() + "Z" for begin in options]})
    elif kind == "next_invite":
        # The time they agreed, if everyone's free then. Otherwise the first that works.
        options = [agreed] if agreed and is_free(busy, agreed, agreed + timedelta(minutes=minutes)) else free_slots(busy, after, minutes=minutes, count=1, zone=zone)
        if options:
            session.add(_invite_draft(deal, "deal.next_meeting_prep", deal.assigned_to_id, "After meeting: a next meeting was agreed and there's no invite yet.", title, options[0], minutes, attendees, event_id=None, meeting_id=None, zone=zone, now=now))


async def process_pending(session: AsyncSession, google: Workspace, now: datetime) -> int:
    """One deal's failure stays its own: it's tried again next tick, then the AE's told."""
    states = (await session.scalars(select(DealStateRecord).where(DealStateRecord.pending_calendar != []).limit(30))).all()
    done = 0
    for state in states:
        deal = await session.get(DealRecord, state.deal_id)
        if deal is None:
            state.pending_calendar = []
            continue
        left = []
        for item in state.pending_calendar or []:
            try:
                await _work(session, google, deal, item, now)
                done += 1
            except GoogleError as error:
                logger.warning("A calendar check for a deal didn't finish: %s", error)
                tries = int(item.get("tries") or 0) + 1
                if tries < MAX_ATTEMPTS:
                    left.append({**item, "tries": tries})
                else:
                    await tell.nudge(session, deal.assigned_to_id, BELL_NUDGE, f"Couldn't check calendars: {deal.name}", "Reconnect Google in Settings, then pick the times by hand.", deal, now, dedupe=f"calendar-failed:{deal.id}:{item.get('kind')}:{now:%Y-%m-%d}")
        state.pending_calendar = left
        await session.commit()
    return done
