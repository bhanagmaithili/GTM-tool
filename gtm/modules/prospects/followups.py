"""Whether a follow-up has been handled since it was set.

A call with any other disposition already clears a follow-up (the classic call log does that). An email from our
side, a LinkedIn or WhatsApp message, or a meeting held with them handles it too, but those come in through many
writers (mailbox sync, logged touches, the calendar, tl;dv), so instead of each writer clearing it, every reader of
follow-ups asks this one question. Automatic sends (Instantly campaigns, sequence emails) don't count: they aren't the
follow-up someone planned.

"Since it was set" is the later of the last call and the last reminder on them; with neither, the day before it's due.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Text, and_, cast, column, func, literal, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID

_activities = table("activities", column("id", UUID), column("contact_id", UUID), column("type"), column("source"), column("created_at"),
                    column("created_by_id", UUID), column("email_from"))  # fmt: skip
_reminders = table("reminders", column("contact_id", UUID), column("created_at"))
_meetings = table("meetings", column("attendees", JSONB), column("scheduled_at"), column("status"), column("is_internal"))
AUTOMATIC = ("instantly", "sequence")
NOT_HELD = ("cancelled", "canceled", "no_show", "rescheduled")


def set_at(contacts: Any):
    """When the follow-up was set, near enough: the later of their last call and their last reminder."""
    # Aliases of their own: inside the touch check below, the bare tables would correlate to its row.
    a, r = _activities.alias("set_by_call"), _reminders.alias("set_by_reminder")
    last_call = select(func.max(a.c.created_at)).where(a.c.contact_id == contacts.c.id, a.c.type == "call").correlate(contacts).scalar_subquery()
    last_reminder = select(func.max(r.c.created_at)).where(r.c.contact_id == contacts.c.id).correlate(contacts).scalar_subquery()
    return func.coalesce(func.greatest(last_call, last_reminder), contacts.c.next_followup_at - timedelta(days=1))


def handled(contacts: Any, now: datetime):
    """True for a contact whose follow-up has been met since it was set. ``contacts`` needs id, email and next_followup_at."""
    a, m = _activities, _meetings
    since = set_at(contacts)
    # An email on their record that isn't from their own address is from our side.
    has_email = func.coalesce(contacts.c.email, "") != ""
    ours = and_(has_email, ~func.lower(func.coalesce(a.c.email_from, "")).contains(func.lower(contacts.c.email)))
    touched = (
        select(literal(1))
        .where(a.c.contact_id == contacts.c.id, a.c.created_at > since, a.c.created_at <= now, a.c.created_by_id.is_not(None),
               func.coalesce(a.c.source, "").not_in(AUTOMATIC),
               or_(a.c.type.in_(("linkedin", "whatsapp")), (a.c.type == "email") & ours))
        .exists()
    )  # fmt: skip
    by_email = and_(has_email, func.lower(cast(m.c.attendees, Text)).contains(func.concat('"', func.lower(contacts.c.email), '"')))
    invited = or_(cast(m.c.attendees, Text).contains(cast(contacts.c.id, Text)), by_email)
    met = (
        select(literal(1))
        .where(invited, m.c.is_internal.is_not(True), m.c.scheduled_at > since, m.c.scheduled_at <= now,
               func.lower(func.coalesce(m.c.status, "scheduled")).not_in(NOT_HELD))
        .exists()
    )  # fmt: skip
    return or_(touched, met)
