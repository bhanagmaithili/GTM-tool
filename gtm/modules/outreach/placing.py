"""Putting each approved email on an inbox with the time it will really go (spec 22.3 and 40.9): inside the person's hours where they are, and never past what the inbox may send that day.

The time is what the card shows. The checks that matter come again when it's taken, in the sender.
"""
from __future__ import annotations

import uuid
from bisect import bisect_left, insort
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import capacity, inbox_limits as limits, own_mailbox
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.vocabulary import EMAIL_CHANNELS, INBOX_ACTIVE, REPLY_EMAIL, SEND_GAP_MINUTES
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, timing
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import outreach_settings

_d = OutreachDraftRecord
_e = EnrollmentRecord
_i = OutreachInboxRecord
PERSONAL = "personal"
NO_INBOX = "No outreach inbox can send yet. Connect one in Settings → My outreach inboxes, or wait for its warm-up to finish."
WARMING = "This inbox is still warming up, so the CRM won't send from it yet. You can send this by hand from it, but too much too soon can hurt its reputation."
INBOX_DOWN = "The inbox that's been emailing them can't send right now, and follow-ups stay on one inbox. It waits until that inbox is back."
FULL = "Today's limit on this inbox is used up."
# The middle of the gap, for the time shown on a card. The real gap is chosen as each email goes.
_AVERAGE_GAP = timedelta(minutes=sum(SEND_GAP_MINUTES) / 2)
# Enough to walk past any queue an inbox could have, without ever spinning on one that can't send.
_MOST_TRIES = 5000


async def last_sent(session: AsyncSession, enrollment_id: uuid.UUID) -> OutreachDraftRecord | None:
    return await session.scalar(select(_d).where(_d.enrollment_id == enrollment_id, _d.channel == "email", _d.sent_at.is_not(None), _d.gmail_thread_id.is_not(None)).order_by(_d.sent_at.desc()).limit(1))


async def sticky_inbox(session: AsyncSession, contact_id: uuid.UUID, sender_id: uuid.UUID | None) -> uuid.UUID | None:
    """The inbox of the campaign's sender this person has already heard from. All their later emails in that rep's campaigns go from it (spec 22.3).
    Never another rep's inbox: a campaign's email goes from the person running it, whoever wrote to them before (Rakesh, 12 Nov)."""
    return await session.scalar(
        select(_d.outreach_inbox_id).join(_i, _i.id == _d.outreach_inbox_id)
        .where(_d.contact_id == contact_id, _d.channel == "email", _d.sent_at.is_not(None), _i.user_id == sender_id).order_by(_d.sent_at.desc()).limit(1)
    )  # fmt: skip


def _inbox_it_answers(draft: OutreachDraftRecord) -> uuid.UUID | None:
    found = ((draft.inputs or {}).get("answers") or {}).get("inbox_id") if draft.channel == REPLY_EMAIL else None
    return uuid.UUID(found) if found else None


def _wait(draft: OutreachDraftRecord, note: str, now: datetime, *, full: bool = False, until: datetime | None = None) -> None:
    draft.capacity_wait, draft.send_note, draft.scheduled_for, draft.updated_at = full, note, until, now


class _Book:
    """What each inbox has on each day. A day is its owner's (their work zone, else the workspace's), as that's how the cap is counted when an email is taken."""

    def __init__(self, conf: dict[str, Any], outreach: dict[str, Any], now: datetime, inboxes: Iterable[OutreachInboxRecord] = (), days: limits.Days | None = None) -> None:
        self.conf, self.outreach, self.now = conf, outreach, now
        self.days = days or limits.Days(conf, now)
        self.inboxes = list(inboxes)
        self.taken: dict[uuid.UUID, list[datetime]] = {}
        self.on_day: Counter[tuple[uuid.UUID, date]] = Counter()
        # Aliases share the daily limit of the mailbox they send through (spec 49.4).
        self.on_mailbox: Counter[tuple[Any, date]] = Counter()

    def today(self, inbox: OutreachInboxRecord) -> date:
        return self.days.of(inbox)

    def _day(self, inbox: OutreachInboxRecord, moment: datetime) -> date:
        return max(self.days.on(moment, inbox.user_id), self.today(inbox))

    def room(self, inbox: OutreachInboxRecord, moment: datetime) -> int:
        day, today = self._day(inbox, moment), self.today(inbox)
        cap = limits.room(inbox, self.outreach, self.now, self.days) if day == today else limits.cap_today(inbox, self.outreach, moment)
        left = cap - self.on_day[(inbox.id, day)]
        if (mailbox := limits.mailbox_of(inbox)) is None:
            return left
        shared = limits.shared_cap(inbox, self.inboxes, self.outreach, self.now if day == today else moment) - (limits.mailbox_used(self.inboxes, mailbox, self.days) if day == today else 0)
        return min(left, shared - self.on_mailbox[(mailbox, day)])

    def hold(self, inbox: OutreachInboxRecord, moment: datetime) -> None:
        insort(self.taken.setdefault(inbox.id, []), moment)
        self.on_day[(inbox.id, self._day(inbox, moment))] += 1
        if (mailbox := limits.mailbox_of(inbox)) is not None:
            self.on_mailbox[(mailbox, self._day(inbox, moment))] += 1

    def release(self, inbox: OutreachInboxRecord, moment: datetime) -> None:
        """Gives back a place taken by hold."""
        self.taken[inbox.id].remove(moment)
        self.on_day[(inbox.id, self._day(inbox, moment))] -= 1
        if (mailbox := limits.mailbox_of(inbox)) is not None:
            self.on_mailbox[(mailbox, self._day(inbox, moment))] -= 1

    def still_good(self, inbox: OutreachInboxRecord, moment: datetime, tz: ZoneInfo, window: timing.Window) -> bool:
        """A time already given holds while it's inside their hours and that day has room. Anything late goes next, so it's judged as of now."""
        when = max(moment, self.now)
        return timing.in_window(when, tz, window) and self.room(inbox, when) > 0

    def next_slot(self, inbox: OutreachInboxRecord, earliest: datetime, tz: ZoneInfo, window: timing.Window) -> datetime:
        """The first time at or after ``earliest`` inside their hours, on a day with room, and a gap from what's around it."""
        taken = self.taken.get(inbox.id, [])
        when = earliest
        for _ in range(_MOST_TRIES):
            if not timing.in_window(when, tz, window):
                when = timing.next_open(when, tz, window, 0)
            if self.room(inbox, when) <= 0:
                when = self.days.tomorrow_starts(when, inbox.user_id)
                continue
            index = bisect_left(taken, when)
            near = [other for other in taken[max(index - 1, 0):index + 1] if abs(other - when) < _AVERAGE_GAP]
            if not near:
                return when
            when = max(near) + _AVERAGE_GAP
        return when


async def _fill_zones(session: AsyncSession, enrollments: Iterable[EnrollmentRecord]) -> None:
    """Someone with no time zone on their campaign gets one as soon as it can be worked out. Nothing to go on, and they stay on the workspace's."""
    for enrollment in enrollments:
        if enrollment.timezone:
            continue
        contact = await session.get(ProspectRecord, enrollment.contact_id)
        account = await session.get(AccountRecord, contact.company_id) if contact is not None and contact.company_id else None
        enrollment.timezone = capacity.timezone_for(contact, account) if contact is not None else None


def _clock(enrollment: EnrollmentRecord, sequence: SequenceRecord, conf: dict[str, Any]) -> tuple[ZoneInfo, timing.Window]:
    return timing.zone(enrollment.timezone, conf["workspace_timezone"]), engine.window_of(conf, sequence, enrollment.timezone)


async def _heard_from(session: AsyncSession, contact_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Who has already had an email from us, so what's next for them is a follow-up and not a first email."""
    if not contact_ids:
        return set()
    rows = await session.scalars(select(_d.contact_id).where(_d.contact_id.in_(contact_ids), _d.channel == "email", _d.outreach_inbox_id.is_not(None), _d.sent_at.is_not(None)).distinct())
    return set(rows.all())


async def _check_placed(session: AsyncSession, book: _Book, inboxes: dict[uuid.UUID, OutreachInboxRecord], conf: dict[str, Any], now: datetime) -> dict[uuid.UUID, list[tuple]]:
    """What's been placed and can no longer go when it said comes back to be placed again. Earliest first, so the first ones keep their day.
    Returns, by inbox, the first emails to people who haven't heard from us that keep a place today: the ones a follow-up due can take the place of (Rakesh, 12 Nov)."""
    placed = (await session.execute(
        select(_d, _e, SequenceRecord).join(_e, _e.id == _d.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
        .where(_d.status == "scheduled", _d.claimed_at.is_(None), _d.channel.in_(EMAIL_CHANNELS), or_(_d.send_via.is_(None), _d.send_via != own_mailbox.OWN)).order_by(func.coalesce(_d.scheduled_for, now))
    )).all()  # fmt: skip
    await _fill_zones(session, [row[1] for row in placed])
    moved_on = await own_mailbox.on_live_deals(session, [row[0].contact_id for row in placed])
    heard = await _heard_from(session, [row[0].contact_id for row in placed])
    firsts: dict[uuid.UUID, list[tuple]] = {}
    for draft, enrollment, sequence in placed:
        inbox = inboxes.get(draft.outreach_inbox_id)
        when = draft.scheduled_for or now
        pressed = draft.send_now_at is not None and book.room(inbox, now) > 0 if inbox is not None else False
        if draft.contact_id in moved_on or inbox is None or inbox.status != INBOX_ACTIVE or not (pressed or book.still_good(inbox, when, *_clock(enrollment, sequence, conf))):
            # Send now couldn't happen, so it waits for its proper time like any other.
            draft.status, draft.send_now_at, draft.send_now_by, draft.updated_at = "approved", None, None, now
            continue
        book.hold(inbox, max(when, now))
        if draft.contact_id not in heard and draft.channel != REPLY_EMAIL and not pressed and book._day(inbox, max(when, now)) == book.today(inbox):
            firsts.setdefault(inbox.id, []).append((max(when, now), draft, enrollment, sequence, inbox))
    return firsts


def places_to_take(firsts: dict[uuid.UUID, list[tuple]], inbox: OutreachInboxRecord, inboxes: dict[uuid.UUID, OutreachInboxRecord]) -> list[tuple]:
    """The first emails to new people a follow-up due on ``inbox`` may take the place of, latest first: those placed today on it and, for an alias, on the
    same rep's other aliases of its mailbox, as they share one daily limit (spec 49.4). Never a mailbox of its own. The order never rests on the database's."""
    mailbox = limits.mailbox_of(inbox)
    shares = [other.id for other in inboxes.values() if other.id != inbox.id and mailbox is not None and limits.mailbox_of(other) == mailbox and other.user_id == inbox.user_id]
    found = [item for inbox_id in (inbox.id, *shares) for item in firsts.get(inbox_id, [])]
    return sorted(found, key=lambda item: (item[0], item[1].scheduled_for or item[0], item[1].approved_at or item[1].created_at, str(item[1].id)), reverse=True)


async def plan(session: AsyncSession, now: datetime) -> int:
    conf = await engine.settings(session)
    outreach = outreach_settings(conf)
    inboxes = {inbox.id: inbox for inbox in (await session.scalars(select(_i))).all()}
    book = _Book(conf, outreach, now, inboxes.values(), await limits.days_for(session, conf, now, {inbox.user_id for inbox in inboxes.values()}))
    firsts = await _check_placed(session, book, inboxes, conf, now)
    rows = (await session.execute(
        select(_d, _e, SequenceRecord, RunRecord).join(_e, _e.id == _d.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).outerjoin(RunRecord, RunRecord.id == _d.run_id)
        .where(_d.status == "approved", _d.channel.in_(EMAIL_CHANNELS), or_(_d.send_via.is_(None), _d.send_via != PERSONAL), or_(_e.status == "active", _d.channel == REPLY_EMAIL), SequenceRecord.reviewed.is_(True))
        .order_by(func.coalesce(RunRecord.due_at, _d.created_at))
    )).all()  # fmt: skip
    await _fill_zones(session, [row[1] for row in rows])
    # Follow-ups go first: someone who's already heard from us ahead of someone new (spec 21.4).
    # An answer to a reply goes from the inbox they wrote to, as that's where the thread is.
    found = [(row, _inbox_it_answers(row[0]) or await sticky_inbox(session, row[0].contact_id, row[1].sender_id)) for row in rows]
    live = await own_mailbox.on_live_deals(session, [row[0].contact_id for row in rows])
    mains = await own_mailbox.main_addresses(session, [row[1].sender_id for row in rows])
    placed_count = 0
    queue = sorted(found, key=lambda item: item[1] is None)
    while queue:
        (draft, enrollment, sequence, run), sticky = queue.pop(0)
        if draft.thread == "reply" and draft.channel != REPLY_EMAIL and await last_sent(session, enrollment.id) is None:
            # What it was to follow never went out. A new thread needs a subject, so a rep has to look.
            draft.status, draft.thread, draft.approved_at, draft.approved_by, draft.updated_at = "draft", "new", None, None, now
            draft.error = "There's no earlier email for this to follow, so it needs a subject of its own."
            continue
        if draft.contact_id in live:
            own_mailbox.place(draft, enrollment, sequence, run, mains.get(enrollment.sender_id), conf, now)
            placed_count += draft.status == "scheduled"
            continue
        if sticky is not None:
            inbox = inboxes.get(sticky)
            if inbox is None or limits.cap_today(inbox, outreach, now) <= 0:
                _wait(draft, INBOX_DOWN, now)
                continue
            choices = [inbox]
        elif (chosen := inboxes.get(draft.chosen_inbox_id)) is not None and chosen.user_id == enrollment.sender_id and limits.cap_today(chosen, outreach, now) > 0:
            # The rep chose its From on the card (spec 49.6). When that one's full, it waits for it, as a sticky one would.
            choices = [chosen]
        else:
            choices = [inbox for inbox in inboxes.values() if inbox.user_id == enrollment.sender_id and limits.cap_today(inbox, outreach, now) > 0]
            if not choices:
                # Someone in warm-up can still go by hand (decision 4 in the plan). The CRM itself never sends in those 21 days.
                warming = any(inbox.user_id == enrollment.sender_id and inbox.status == limits.INBOX_ACTIVE for inbox in inboxes.values())
                _wait(draft, WARMING if warming else NO_INBOX, now, full=warming)
                continue
        # Most room first; on a tie, the inbox that can send soonest, never the database's row order (it once picked the one still in its gap).
        best = max(choices, key=lambda item: (book.room(item, now), -max(item.next_send_at or now, now).timestamp()))
        earliest = max(now, best.next_send_at or now, run.due_at if run is not None and run.due_at else now, draft.send_after or now)
        full_today = book.room(best, now) <= 0
        if full_today and sticky is not None:
            # A follow-up that's due goes before a first email to someone new: it takes the place of the latest of those placed today on this inbox, which is placed again
            # behind it. Only when it can really go today; otherwise nobody's place is taken for nothing.
            # When what's full is the limit its main mailbox shares across aliases, the place can be on any alias of that mailbox.
            for slot_taken, other, other_enrollment, other_sequence, other_inbox in places_to_take(firsts, best, inboxes):
                book.release(other_inbox, slot_taken)
                if book.room(best, now) > 0 and book._day(best, book.next_slot(best, earliest, *_clock(enrollment, sequence, conf))) == book.today(best):
                    firsts[other_inbox.id].remove((slot_taken, other, other_enrollment, other_sequence, other_inbox))
                    other.status, other.send_now_at, other.send_now_by, other.updated_at = "approved", None, None, now
                    other_run = await session.get(RunRecord, other.run_id) if other.run_id else None
                    queue.append(((other, other_enrollment, other_sequence, other_run), None))
                    full_today = False
                    break
                book.hold(other_inbox, slot_taken)
        slot = book.next_slot(best, earliest, *_clock(enrollment, sequence, conf))
        book.hold(best, slot)
        if full_today:
            # It stays approved, so it can still be sent by hand today, with the time it'll go by itself.
            _wait(draft, FULL, now, full=True, until=slot)
            continue
        draft.status, draft.outreach_inbox_id, draft.scheduled_for, draft.capacity_wait, draft.send_note, draft.send_via, draft.updated_at = "scheduled", best.id, slot, False, None, "gmail_api", now
        placed_count += 1
    return placed_count
