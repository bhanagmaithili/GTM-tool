"""A person's status, worked out. Nobody tags what the CRM already knows, and what a person decided stays theirs.

The same order as accounts/lifecycle.py: a person's decision, a customer, a meeting coming up, an open deal, a held
meeting, then being worked. It's read from deals, meetings, touches and campaigns each time, so it can't go stale when a
deal moves. The stored column still holds what was logged, and campaigns stop on that (sequences/rules.py, contact_stop),
so working the status out never ends a campaign.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import Boolean, DateTime, String, Text, and_, case, cast, column, false, func, literal, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.customers import is_customer
from gtm.modules.dealcycle.vocabulary import CLOSED
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.prospects.vocabulary import CUSTOMER_STATUS, DECISION_STATUSES, INVALID_PHONE, NO_ANSWER, REACH_OUT_LATER
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.rules import TOUCHES
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.platform.types import utc_now_naive

UNSET = "unset"
# Reprospect is parked for later, so only a deal someone is working now counts as open, as on Accounts.
NOT_OPEN = (*CLOSED, "reprospect")
WORKED_WITHIN = timedelta(days=90)

_deals = table("deals", column("id", UUID), column("company_id", UUID), column("stage", String), column("deleted_at"))
_deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
_meetings = table("meetings", column("attendees", JSONB), column("scheduled_at", DateTime), column("status", String), column("is_internal", Boolean))
_activities = table("activities", column("contact_id", UUID), column("type", String), column("created_at", DateTime))


def in_campaign() -> ColumnElement[bool]:
    return P.id.in_(select(EnrollmentRecord.contact_id).where(EnrollmentRecord.status.in_(OPEN_ENROLLMENT)))


def on_open_deal() -> ColumnElement[bool]:
    """On a live deal someone is working, or at its account: everyone there is linked to it anyway, a new person just not yet."""
    d, link = _deals, _deal_contacts
    live = (d.c.deleted_at.is_(None), d.c.stage.not_in(NOT_OPEN))
    linked = select(link.c.contact_id).select_from(link.join(d, d.c.id == link.c.deal_id)).where(*live)
    return or_(P.id.in_(linked), P.company_id.in_(select(d.c.company_id).where(*live, d.c.company_id.is_not(None))))


def _at_meeting(*when) -> ColumnElement[bool]:
    """Invited to such an outside meeting. Each list runs once, however many people there are."""
    m = _meetings
    # Attendees is a list on every meeting today; the guard stops one that isn't from failing the whole list.
    people = func.jsonb_array_elements(case((func.jsonb_typeof(m.c.attendees) == "array", m.c.attendees), else_=literal("[]", JSONB))).table_valued("value", joins_implicitly=True)
    such = (func.coalesce(m.c.is_internal, False).is_(False), *when)
    by_email = select(func.lower(people.c.value.op("->>")("email"))).select_from(m, people).where(*such)
    by_record = select(people.c.value.op("->>")("contact_id")).select_from(m, people).where(*such, people.c.value.op("->>")("contact_id").is_not(None))
    return or_(func.lower(P.email).in_(by_email), cast(P.id, Text).in_(by_record))


def _meeting_coming_up(now) -> ColumnElement[bool]:
    return _at_meeting(_meetings.c.status == "scheduled", _meetings.c.scheduled_at > now)


def _meeting_held() -> ColumnElement[bool]:
    # Only once it's marked so. "Scheduled" in the past just means nothing's been logged (meetings/autoheld.py).
    return _at_meeting(_meetings.c.status == "completed")


def has_meeting() -> ColumnElement[bool]:
    """A real meeting, coming up or held, not what an older status says."""
    return or_(_meeting_coming_up(utc_now_naive()), _meeting_held())


def ever_called() -> ColumnElement[bool]:
    """Anyone has called them, whichever SDR had them at the time."""
    a = _activities
    return P.id.in_(select(a.c.contact_id).where(a.c.type == "call", a.c.contact_id.is_not(None)))


def usable_phone() -> ColumnElement[bool]:
    """A number we don't know to be wrong."""
    return and_(P.phone.is_not(None), P.phone != "", func.coalesce(P.phone_status, "unknown") != INVALID_PHONE)


def _decided() -> ColumnElement[bool]:
    """A stored decision. The call screen used to set Reach Out Later on every unanswered call, and nobody decided those. A
    person picking it has to give a reason, so a reason always keeps it."""
    stored = func.lower(P.account_status)
    only_unanswered = and_(
        stored == REACH_OUT_LATER,
        func.coalesce(P.call_disposition, "") == NO_ANSWER,
        func.coalesce(func.trim(P.account_status_reason), "") == "",
    )
    return and_(stored.in_(DECISION_STATUSES), ~only_unanswered)


def worked_out_status() -> ColumnElement:
    """The status to show and filter on, for any query over ProspectRecord."""
    a = _activities
    now = utc_now_naive()
    touched = select(a.c.contact_id).where(a.c.type.in_(TOUCHES), a.c.created_at >= now - WORKED_WITHIN, a.c.contact_id.is_not(None))
    return case(
        (_decided(), func.lower(P.account_status)),
        (is_customer(P.company_id), CUSTOMER_STATUS),
        (_meeting_coming_up(now), "meeting_booked"),
        (on_open_deal(), "in_pipeline"),
        (_meeting_held(), "meeting_done"),
        (or_(P.id.in_(touched), in_campaign()), "in_progress"),
        else_=None,
    )


def status_clause(values: tuple[str, ...]) -> ColumnElement[bool]:
    worked_out = worked_out_status()
    named = [value for value in values if value != UNSET]
    return or_(worked_out.in_(named) if named else false(), worked_out.is_(None) if UNSET in values else false())
