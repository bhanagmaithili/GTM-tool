"""An account's status, worked out. Nobody tags what the CRM already knows, and what a person decided stays theirs.

A person's decision (accounts/vocabulary.py, DECISION_STATUSES) is stored, and it comes first. Everything else is read from
deals, meetings, touches and campaigns each time, so it can't go stale: a customer, then a deal at Demo scheduled or later (In Pipeline,
even with a meeting coming up: the demo is that deal's own meeting), then a meeting coming up, any other open deal (still In Pipeline),
a held meeting, then being worked. Anything else stored in the column is older and isn't read.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import Boolean, CompoundSelect, DateTime, Select, String, case, column, exists, func, or_, select, table, union
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.customers import customer_accounts
from gtm.modules.accounts.engagement import touched_since
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import CUSTOMER_STATUS, DECISION_STATUSES
from gtm.modules.dealcycle.vocabulary import CLOSED
from gtm.platform.types import utc_now_naive
from gtm.platform import workspace

deals = workspace.table(
    "deals", column("id", UUID), column("company_id", UUID), column("deleted_at"), column("stage"), column("assigned_to_id", UUID), column("sdr_id", UUID), column("created_at", DateTime),
)  # fmt: skip
meetings = table(
    "meetings", column("id", UUID), column("company_id", UUID), column("deal_id", UUID), column("scheduled_at", DateTime), column("status", String), column("is_internal", Boolean), column("created_at", DateTime),
)  # fmt: skip
_contacts = table("contacts", column("id", UUID), column("company_id", UUID))
_enrollments = table("enrollments", column("contact_id", UUID), column("status", String))
_sourcing = table("sourcing_accounts", column("company_id", UUID), column("status", String), column("review_after"), column("is_test", Boolean))
# Reprospect is parked for later, so only a deal someone is working now counts as open here.
NOT_OPEN = (*CLOSED, "reprospect")
# A deal still at these stages is a first conversation: it counts as In Pipeline, but a meeting coming up outranks it (Meeting Booked).
# From Demo scheduled on, the deal is the story and In Pipeline comes first (Rakesh's feedback, 19 Nov 2026).
EARLY_STAGES = ("discovery_scheduled", "discovery_done")
_RUNNING = ("active", "paused", "queued")
WORKED_WITHIN = timedelta(days=90)
BOOKED_MEETING, HELD_MEETING = "scheduled", "completed"


def open_deal_accounts(*also) -> Select:
    """The accounts with a live deal someone is working, as one uncorrelated IN list."""
    return select(deals.c.company_id).where(deals.c.deleted_at.is_(None), deals.c.stage.not_in(NOT_OPEN), deals.c.company_id.is_not(None), *also)


# The Marketing Lead (MQL) stage is a lead waiting for a rep, not a deal anyone is working.
MQL_STAGE = "new_stage_18"


def worked_deal_accounts() -> Select:
    """The accounts with a deal being worked right now (open, not reprospect, not still a Marketing Lead): mail with their people is deal correspondence, not outreach."""
    return open_deal_accounts(deals.c.stage != MQL_STAGE)


def outreach_off_accounts() -> CompoundSelect:
    """Accounts where a call, email or LinkedIn touch is not outreach to a prospect: a deal is being worked there, or it is already a customer (Rakesh, 20 Nov)."""
    return union(worked_deal_accounts(), customer_accounts())


def not_outreach_off(contact_column: ColumnElement) -> ColumnElement[bool]:
    """True for a touch on a person who is not at such an account (and for one on nobody): the one condition every outreach count and list shares."""
    return func.coalesce(contact_column.not_in(select(_contacts.c.id).where(_contacts.c.company_id.in_(outreach_off_accounts()))), True)


def late_deal_accounts() -> Select:
    """The accounts with a live deal at Demo scheduled or later."""
    return open_deal_accounts(deals.c.stage.not_in(EARLY_STAGES))


def has_open_deal(account_id: object) -> ColumnElement[bool]:
    """Whether this account, a column or a value, has a live deal someone is working."""
    return exists().where(deals.c.company_id == account_id, deals.c.deleted_at.is_(None), deals.c.stage.not_in(NOT_OPEN))


def external(m=meetings) -> ColumnElement[bool]:
    return func.coalesce(m.c.is_internal, False).is_(False)


def _meeting_accounts(*when) -> CompoundSelect:
    """Accounts with such a meeting, on the account itself or on one of its live deals."""
    m = meetings
    on_account = select(m.c.company_id).where(m.c.company_id.is_not(None), external(), *when)
    on_deal = select(deals.c.company_id).select_from(m.join(deals, deals.c.id == m.c.deal_id)).where(deals.c.deleted_at.is_(None), deals.c.company_id.is_not(None), external(), *when)
    return union(on_account, on_deal)


def review_later_accounts(today: date) -> Select:
    """Accounts ignored in Account Research until a date that hasn't come."""
    s = _sourcing.c
    return select(s.company_id).where(s.status == "ignored", s.review_after > today, s.company_id.is_not(None), s.is_test.is_(False))


def worked_out_status() -> ColumnElement:
    """The status to show and filter on, for any query over AccountRecord. Each list runs once, however many rows there are."""
    a, m = AccountRecord, meetings
    now = utc_now_naive()
    stored = func.lower(a.account_status)
    running = select(_contacts.c.company_id).select_from(_enrollments.join(_contacts, _contacts.c.id == _enrollments.c.contact_id)).where(_enrollments.c.status.in_(_RUNNING), _contacts.c.company_id.is_not(None))
    return case(
        (stored.in_(DECISION_STATUSES), stored),
        (a.id.in_(customer_accounts()), CUSTOMER_STATUS),
        (a.id.in_(late_deal_accounts()), "in_pipeline"),
        (a.id.in_(_meeting_accounts(m.c.status == BOOKED_MEETING, m.c.scheduled_at > now)), "meeting_booked"),
        (a.id.in_(open_deal_accounts()), "in_pipeline"),
        # A meeting only counts as held once it's marked so. "Scheduled" in the past just means nothing's been logged (meetings/autoheld.py).
        (a.id.in_(_meeting_accounts(m.c.status == HELD_MEETING)), "meeting_done"),
        (or_(a.id.in_(touched_since(now - WORKED_WITHIN)), a.id.in_(running)), "in_progress"),
        else_=None,
    )
