"""Why people in a rep's campaigns haven't started, one reason each, so "Waiting for room" only ever means room; and what the room comes to."""
from __future__ import annotations

import hashlib
import math
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import capacity, fit_hold, inbox_limits
from gtm.modules.outreach.models import OutreachInboxRecord, WaitingAckRecord
from gtm.modules.outreach.waiting_schemas import StartsLater, WaitingHeld, WaitingSummary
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


NURTURE = "nurture"
_KINDS = ("not_a_fit", "account_hold", "campaign_off", "starts_later")


def _day(moment: datetime) -> str:
    return f"{moment:%d %b}"


def start_words(start_after: datetime, start_reason: str | None, enrolled_at: datetime | None, you: bool = True) -> str:
    """Why a start date is what it is, wherever one is shown (Rakesh, 14 Nov). Older rows have no reason: a plain date."""
    if start_reason == NURTURE and enrolled_at is not None:
        days = round((start_after - enrolled_at).total_seconds() / 86400)
        chose = "you chose Nurture" if you else "Nurture was chosen"
        return f"Their campaign finished with no reply and {chose} on {_day(enrolled_at)}. It starts again on {_day(start_after)}, {days} days later."
    return f"Starts on {_day(start_after)}."


def classify(*, fit_note: str | None, hold: Any, sequence_live: bool, sequence_name: str | None, start_after: datetime | None, account: str | None, now: datetime, viewer: uuid.UUID | None = None, start_reason: str | None = None, enrolled_at: datetime | None = None, enrolled_by: uuid.UUID | None = None) -> tuple[str, str] | None:
    """(kind, words) for why this person isn't just waiting for room, or None when room is all it's waiting for."""
    if fit_note is not None:
        return "not_a_fit", fit_hold.reason(fit_note)
    if hold is not None:
        return "account_hold", account_holds.words(hold, account, rep=viewer)
    if not sequence_live:
        return "campaign_off", f"The campaign{f' {sequence_name}' if sequence_name else ''} isn't live, so nobody starts in it until it's set live."
    if start_after is not None and start_after > now:
        return "starts_later", start_words(start_after, start_reason, enrolled_at, you=viewer is None or enrolled_by is None or viewer == enrolled_by)
    return None


def key_of(kind: str, words: str) -> str:
    """What "Keep waiting" and a stale End campaign compare: the kind and the words as they read."""
    return f"{kind}:{hashlib.sha1(words.encode()).hexdigest()[:16]}"


def one_reason(*, fit_note: str | None, hold: Any, sequence_live: bool, sequence_name: str | None, start_after: datetime | None, account: str | None, now: datetime, viewer: uuid.UUID | None = None, start_reason: str | None = None, enrolled_at: datetime | None = None, enrolled_by: uuid.UUID | None = None) -> str | None:
    """The reason this person isn't just waiting for room, or None when room is all it's waiting for. `viewer`: who reads it, where that may not be the rep who placed a hold."""
    found = classify(fit_note=fit_note, hold=hold, sequence_live=sequence_live, sequence_name=sequence_name, start_after=start_after, account=account, now=now, viewer=viewer, start_reason=start_reason, enrolled_at=enrolled_at, enrolled_by=enrolled_by)
    return found[1] if found else None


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


async def classified(session: AsyncSession, now: datetime, queued: list[Any], viewer: uuid.UUID | None = None) -> dict[uuid.UUID, tuple[str, str]]:
    """Why each of these queued people isn't just waiting for room, by enrollment, with its kind; those waiting for room only aren't in it. Two queries for the lot.
    `queued` rows: enrollment id, account name, company id, sequence status and name, start_after, then optionally start_reason, enrolled_at, enrolled_by."""
    if not queued:
        return {}
    notes = await fit_hold.notes_for(session, [row[0] for row in queued])
    holds = await account_holds.active(session, {row[2] for row in queued}, now.date())
    found = {}
    for enrollment_id, account, company_id, status, sequence_name, start_after, *more in queued:
        reason, enrolled_at, enrolled_by = (more + [None, None, None])[:3]
        why = classify(fit_note=notes.get(enrollment_id), hold=account_holds.on(holds, company_id), sequence_live=status == "active", sequence_name=sequence_name, start_after=start_after, account=account, now=now, viewer=viewer,
                       start_reason=reason, enrolled_at=enrolled_at, enrolled_by=enrolled_by)  # fmt: skip
        if why is not None:
            found[enrollment_id] = why
    return found


async def reasons(session: AsyncSession, now: datetime, queued: list[Any], viewer: uuid.UUID | None = None) -> dict[uuid.UUID, str]:
    """The words alone, for the people list on a campaign."""
    return {key: words for key, (_kind, words) in (await classified(session, now, queued, viewer)).items()}


async def split(session: AsyncSession, rep: uuid.UUID, conf: dict[str, Any], now: datetime, queued: list[Any]) -> tuple[int, list[WaitingHeld], list[StartsLater], WaitingSummary | None]:
    """(people waiting for room only, those held for something else, those only scheduled to start later, the rep's summary). `queued` rows: enrollment id, person, account name, company id, sequence status and name, start_after, start_reason, enrolled_at, enrolled_by.
    A line the rep chose to keep waiting on stays out until its reason changes; it isn't room either."""
    why = await classified(session, now, [(row[0], *row[2:]) for row in queued])
    acked = {row.enrollment_id: row.reason_key for row in (await session.scalars(select(WaitingAckRecord).where(WaitingAckRecord.enrollment_id.in_(list(why))))).all()} if why else {}
    held: list[WaitingHeld] = []
    later: list[StartsLater] = []
    for enrollment_id, person, account, _company, _status, _name, start_after, *_rest in queued:
        if enrollment_id not in why:
            continue
        kind, words = why[enrollment_id]
        key = key_of(kind, words)
        if acked.get(enrollment_id) == key:
            continue
        if kind == "starts_later":
            later.append(StartsLater(enrollment_id=enrollment_id, contact_id=person.id, name=person.name, account=account, starts_on=start_after.date(), key=key, note=words))
        else:
            held.append(WaitingHeld(enrollment_id=enrollment_id, contact_id=person.id, name=person.name, account=account, kind=kind if kind in _KINDS else "other", key=key, note=words))
    room = len(queued) - len(why)
    later.sort(key=lambda one: one.starts_on)
    return room, held, later, await summarise(session, rep, conf, now, room)
