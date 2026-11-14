"""Who did what: each activity or meeting as engagement on our side (the rep's) or theirs (the client's).

Ours: an email from our domains to someone outside them (outreach domains included, so Instantly sends
count as ours); every call we place; a LinkedIn or WhatsApp touch a rep logs. Theirs: a reply (whatever
the row's sender says: Instantly's poller writes our address on their replies), an email from outside our
domains that isn't bulk mail, a call from them, a call someone picked up (a conversation is both sides, by
the reports' one call rule) and a meeting that was held (both sides). Never engagement: notes, comments,
stage and field changes, imports, opens, clicks and bounces, email between teammates, bulk mail, booking
notices, and meetings that were cancelled or moved. A calendar change our side made (scheduling or moving a meeting we
organise, accepting their proposed time or their invite) is ours. A no-show is kept as the client's missed meeting, a
warning, not engagement.

Some writers leave more than one row per touch: Aircall's conversation intelligence is a ``transcript`` row
of its call, tl;dv writes a meeting row beside the calendar's and two activities for it, and the calendar
and tl;dv can both hold the same meeting. Each comes back as the one touch it was.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from gtm.modules.engagement import answer, asks
from gtm.modules.reports.calls import Dispositions, classify
from gtm.modules.reports.mail import MANUAL_LOG_SEND_STATUSES
from gtm.platform.domains import addresses, is_bulk, is_ours

Side = Literal["rep", "client"]
TOUCH_TYPES = ("email", "call", "meeting", "transcript", "linkedin", "whatsapp", "imessage", "video_pitch")
NOT_HELD = frozenset({"cancelled", "canceled", "rescheduled", "no_show"})
NO_SHOW = "no_show"
# A meeting logged as an activity and the calendar's meeting row within a day of it are one meeting;
# two meeting rows (the calendar's, tl;dv's) starting within minutes of each other are one meeting.
SAME_MEETING = timedelta(days=1)
SAME_SLOT = timedelta(minutes=10)
# Not someone's touch: opens, clicks, bounces and status changes the mail tools record as email rows.
_MAIL_EVENTS = frozenset({"", "email_sent"})


@dataclass(frozen=True, slots=True)
class Event:
    at: datetime
    side: Side
    channel: str  # email, call, meeting, linkedin, whatsapp
    kind: str  # email_sent, reply, call, conversation, meeting, no_show, linkedin, whatsapp
    contact_id: uuid.UUID | None = None
    activity_id: uuid.UUID | None = None
    meeting_id: uuid.UUID | None = None
    rep_id: uuid.UUID | None = None  # the teammate on it: who sent, called or logged it, or whose inbox their reply reached
    people: tuple[uuid.UUID, ...] = ()  # a calendar meeting's attendees from the client, by the calendar's match
    ack: bool = False  # a client's thank-you or calendar notice: their touch, but nobody has to answer it (gtm.modules.engagement.asks)

    @property
    def counts(self) -> bool:
        """Whether it's engagement: a no-show is shown, never counted."""
        return self.kind != NO_SHOW

    @property
    def persons(self) -> tuple[uuid.UUID, ...]:
        """The client's people it involved: its prospect, or a meeting's attendees."""
        return tuple(dict.fromkeys((self.contact_id, *self.people))) if self.contact_id else self.people


def _meta(row: Any) -> dict[str, Any]:
    return row.metadata if isinstance(row.metadata, dict) else {}


def _ack(row: Any, meta: dict[str, Any]) -> bool:
    """One reading for every kind of client email (a reply the CRM filed as one, or plain mail): nothing for us to answer? What the model
    read of it when it has been read, else the plain reading (gtm.modules.engagement.asks)."""
    return asks.is_ack(getattr(row, "email_subject", None), getattr(row, "content", None), read=answer.stored(meta))


def _email(row: Any) -> list[Event]:
    meta = _meta(row)
    event = str(meta.get("event_type") or "").strip().lower()
    if event == "reply_received" or (row.source or "").lower() == "email_reply":
        return [Event(row.created_at, "client", "email", "reply", row.contact_id, row.id, rep_id=row.created_by_id, ack=_ack(row, meta))]
    if event == "manual_email_logged":
        sent = str(meta.get("email_status") or "").strip().lower() in MANUAL_LOG_SEND_STATUSES
        return [Event(row.created_at, "rep", "email", "email_sent", row.contact_id, row.id, rep_id=row.created_by_id)] if sent else []
    if event not in _MAIL_EVENTS:
        return []
    sender = row.email_from
    if not sender or is_bulk(sender):
        return []
    if is_ours(sender):
        recipients = [*addresses(row.email_to), *addresses(row.email_cc), *addresses(getattr(row, "email_bcc", None))]
        if recipients and all(is_ours(address) for address in recipients):
            return []  # between teammates
        return [Event(row.created_at, "rep", "email", "email_sent", row.contact_id, row.id, rep_id=row.created_by_id)]
    return [Event(row.created_at, "client", "email", "reply", row.contact_id, row.id, rep_id=row.created_by_id, ack=_ack(row, meta))]


def email_side(row: Any) -> Side | None:
    """Whose an email row is by these rules: ours, theirs, or nobody's (bulk mail, between teammates, an open or a bounce)."""
    found = _email(row)
    return found[0].side if found else None


def _both(at: datetime, contact_id: uuid.UUID | None, activity_id: uuid.UUID | None = None, meeting_id: uuid.UUID | None = None,
          rep_id: uuid.UUID | None = None, people: tuple[uuid.UUID, ...] = ()) -> list[Event]:  # fmt: skip
    return [Event(at, "rep", "meeting", "meeting", contact_id, activity_id, meeting_id, rep_id, people),
            Event(at, "client", "meeting", "meeting", contact_id, activity_id, meeting_id, rep_id, people)]  # fmt: skip


def _attendees(raw: Any, emails: dict[str, uuid.UUID], allowed: frozenset[uuid.UUID] | None = None) -> tuple[uuid.UUID, ...]:
    """The client's people on the invite: by the calendar's match, else by their email. With ``allowed``, only those:
    the calendar matches a teammate or another account's contact just as well, and neither is the scope's client."""
    found: dict[uuid.UUID, None] = {}
    for attendee in raw if isinstance(raw, list) else []:
        if not isinstance(attendee, dict):
            continue
        try:
            person = uuid.UUID(str(attendee["contact_id"]))
        except (KeyError, TypeError, ValueError):
            person = emails.get(str(attendee.get("email") or "").strip().lower())
        if person is not None and (allowed is None or person in allowed):
            found[person] = None
    return tuple(found)


def _inbound(row: Any) -> bool:
    meta = _meta(row)
    return "inbound" in (str(meta.get("direction") or "").lower(), str(meta.get("data_direction") or "").lower())


def from_activities(rows: list[Any], kinds: Dispositions, tldv_meetings: frozenset[str] = frozenset()) -> list[Event]:
    """Engagement in activity rows (each row once): an Aircall call's several rows, its transcript included, are one call,
    and a tl;dv activity whose meeting row is in ``tldv_meetings`` is that meeting's."""
    events: list[Event] = []
    calls: dict[Any, list[Any]] = {}
    transcribed: set[Any] = set()
    for row in rows:
        kind = (row.type or "").lower()
        source = (row.source or "").lower()
        if kind == "email":
            events += _email(row)
        elif kind == "call":
            calls.setdefault(row.call_id or row.id, []).append(row)
        elif kind == "transcript" and (source == "aircall" or (getattr(row, "medium", None) or "").lower() == "call"):
            if row.call_id:
                transcribed.add(row.call_id)  # a transcript means somebody spoke
        elif kind == "transcript" and source == "tldv":
            continue  # its meeting is already a touch, once
        elif kind == "meeting" and (source == "instantly" or str(_meta(row).get("event_type") or "").lower() == "lead_meeting_booked"):
            continue  # a booking notice: the meeting itself comes from the calendar
        elif kind == "meeting" and source == "tldv" and str(_meta(row).get("meeting_id") or "") in tldv_meetings:
            continue
        elif kind in ("meeting", "transcript"):
            events += _both(row.created_at, row.contact_id, row.id, rep_id=row.created_by_id)
        elif kind in ("linkedin", "whatsapp", "imessage", "video_pitch"):
            inbound = isinstance(row.metadata, dict) and str(row.metadata.get("direction", "")).lower() == "inbound"
            side: Side = "client" if inbound else "rep"
            events.append(Event(row.created_at, side, kind, kind, row.contact_id, row.id, rep_id=row.created_by_id))
    for call_id, group in calls.items():
        group.sort(key=lambda row: row.created_at)
        first = group[0]
        connected = classify(group, kinds)[1] or call_id in transcribed
        if any(_inbound(row) for row in group):
            # They called us: reaching out is theirs; a call we picked up is a conversation on our side too.
            events.append(Event(first.created_at, "client", "call", "call", first.contact_id, first.id, rep_id=first.created_by_id))
            if connected:
                events.append(Event(first.created_at, "rep", "call", "conversation", first.contact_id, first.id, rep_id=first.created_by_id))
            continue
        events.append(Event(first.created_at, "rep", "call", "call", first.contact_id, first.id, rep_id=first.created_by_id))
        if connected:
            events.append(Event(first.created_at, "client", "call", "conversation", first.contact_id, first.id, rep_id=first.created_by_id))
    return events


@dataclass(frozen=True, slots=True)
class Upcoming:
    id: uuid.UUID
    title: str
    at: datetime


def from_meetings(rows: list[Any], now: datetime, emails: dict[str, uuid.UUID] | None = None,
                  allowed: frozenset[uuid.UUID] | None = None) -> tuple[list[Event], list[Upcoming]]:  # fmt: skip
    """Held meetings (both sides) and no-shows from the calendar, and the meetings still to come; ``emails`` (lowercased)
    finds the scope's prospects on an invite the calendar didn't match, and ``allowed`` limits who is named on it."""
    events: list[Event] = []
    upcoming: list[Upcoming] = []
    emails = emails or {}
    kept: list[datetime] = []
    # The calendar's row before tl;dv's copy of the same meeting.
    for meeting in sorted(rows, key=lambda m: (m.scheduled_at or datetime.min, (getattr(m, "external_source", None) or "") == "tldv")):
        if meeting.is_internal or meeting.scheduled_at is None:
            continue
        status = (meeting.status or "scheduled").lower()
        moved_at = getattr(meeting, "rep_moved_at", None)
        if moved_at is not None and moved_at <= now and status not in ("cancelled", "canceled"):
            # Our side scheduled or moved it, or accepted their invite or proposed time: the rep's move. It carries no meeting,
            # so nothing shows the meeting's title through it (some mailboxes are map-only).
            events.append(Event(moved_at, "rep", "calendar", "calendar", rep_id=meeting.owner_user_id))
        if status in NOT_HELD and status != NO_SHOW:
            continue  # cancelled or moved: nothing, and no reason to hide a copy that was held
        if any(abs(meeting.scheduled_at - at) <= SAME_SLOT for at in kept):
            continue
        kept.append(meeting.scheduled_at)
        if meeting.scheduled_at >= now:
            if status not in NOT_HELD:
                upcoming.append(Upcoming(meeting.id, meeting.title or "Meeting", meeting.scheduled_at))
        elif status == NO_SHOW:
            events.append(Event(meeting.scheduled_at, "client", "meeting", NO_SHOW, meeting_id=meeting.id, people=_attendees(meeting.attendees, emails, allowed)))
        elif status not in NOT_HELD:
            people = _attendees(meeting.attendees, emails, allowed)
            events += _both(meeting.scheduled_at, None, meeting_id=meeting.id, rep_id=meeting.owner_user_id, people=people)
    return events, sorted(upcoming, key=lambda meeting: meeting.at)


def merge(activity_events: list[Event], meeting_events: list[Event]) -> list[Event]:
    """Both kinds, newest first; a meeting logged as an activity near a calendar meeting counts once (the calendar's)."""
    held = [event.at for event in meeting_events if event.kind == "meeting" and event.side == "client"]
    kept = [event for event in activity_events if event.kind != "meeting" or not any(abs(event.at - at) <= SAME_MEETING for at in held)]
    return sorted([*kept, *meeting_events], key=lambda event: event.at, reverse=True)
