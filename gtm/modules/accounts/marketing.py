"""Marketing Inbound's share of the account and prospect lists, and who works its accounts (main's rules, October 2026).

- A marketing-only account (``lead_origin`` "marketing") lives in Marketing Inbound; its own AE and SDR work it there.
- A shared account is a regular account that got a Marketing Inbound prospect (``marketing_shared_at``). It stays in
  Accounts with its sourcing AE and SDR, and shows in Marketing Inbound with its own marketing AE and SDR.
- The default lists leave marketing-only accounts out, except an old one an SDR worked before it was moved over:
  moved by an event-tag import, created before October 2026, and an SDR is assigned on it, owns one of its prospects
  or logged an activity on one. Those show in both views.
- A prospect with its own marketing mark shows only in Marketing Inbound, even on a worked account.
- The marketing role works Marketing Inbound with admin-level rights, and only there: it edits marketing-only and
  shared accounts and marketing prospects. A shared account's marketing AE and SDR may edit it too.

Owner changes still go through the classic endpoints: with ``origin=marketing`` they write a shared account's
marketing pair and move only its marketing prospects (app/services/marketing_owner_assignment.py).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, Protocol

from sqlalchemy import CompoundSelect, case, column, func, or_, select, table, union
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.models import AccountRecord as A
from gtm.platform.auth import Actor
from gtm.platform.identity import MARKETING_ROLES, UserRecord

MARKETING = "marketing"
# Accounts created from this date are the marketing push's own: purely marketing, even when moved and worked.
FRESH_MARKETING_CUTOFF = datetime(2026, 10, 1)
Role = Literal["ae", "sdr"]

_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("sdr_id", UUID))
_activities = table("activities", column("contact_id", UUID), column("created_by_id", UUID))


class MarketingFields(Protocol):
    lead_origin: str | None
    marketing_shared_at: datetime | None


class Owned(MarketingFields, Protocol):
    assigned_to_id: uuid.UUID | None
    sdr_id: uuid.UUID | None
    marketing_ae_id: uuid.UUID | None
    marketing_sdr_id: uuid.UUID | None


def in_marketing_inbound() -> ColumnElement[bool]:
    """Marketing Inbound's accounts: the marketing-only ones and the shared ones."""
    return or_(A.lead_origin == MARKETING, A.marketing_shared_at.is_not(None))


def worked_marketing_ids() -> CompoundSelect:
    """The old marketing accounts an SDR worked before an event-tag import moved them over (they show in Accounts too).

    Only the moved accounts created before the cutoff are candidates (a few hundred at most). The SDR checks join from
    them through the indexes: an SDR on the account, an SDR owning one of its prospects, or an SDR's activity on one.
    The lists use it as one uncorrelated IN list, so an ordinary list never reads the activity log.
    """
    moved = A.__table__.alias("moved_marketing")
    owned, worked = _contacts.alias("sdr_owned_prospects"), _contacts.alias("sdr_worked_prospects")
    logged, by = _activities.alias("sdr_activities"), UserRecord.__table__.alias("sdr_authors")
    candidate = (moved.c.lead_origin == MARKETING, moved.c.marketing_moved_at.is_not(None), moved.c.created_at < FRESH_MARKETING_CUTOFF)
    candidates = select(moved.c.id).where(*candidate)
    on_account = select(moved.c.id).where(*candidate, moved.c.sdr_id.is_not(None))
    owns_prospect = select(owned.c.company_id).where(owned.c.company_id.in_(candidates), owned.c.sdr_id.is_not(None))
    logged_activity = (
        select(worked.c.company_id)
        .select_from(worked.join(logged, logged.c.contact_id == worked.c.id).join(by, by.c.id == logged.c.created_by_id))
        .where(worked.c.company_id.in_(candidates), func.lower(by.c.role) == "sdr")
    )
    return union(on_account, owns_prospect, logged_activity)


def worked_marketing_account() -> ColumnElement[bool]:
    """An old marketing account an SDR worked before an event-tag import moved it over: it shows in Accounts too."""
    return A.id.in_(worked_marketing_ids())


def outside_marketing_only() -> ColumnElement[bool]:
    """The default lists: every account but the marketing-only ones, except the worked ones above."""
    return or_(A.lead_origin.is_(None), A.lead_origin != MARKETING, worked_marketing_account())


def owner_column(role: Role, marketing_view: bool) -> ColumnElement:
    """The AE or SDR a list shows and filters by; in Marketing Inbound, a shared account's marketing pair."""
    own = A.assigned_to_id if role == "ae" else A.sdr_id
    if not marketing_view:
        return own
    return case((A.lead_origin == MARKETING, own), else_=A.marketing_ae_id if role == "ae" else A.marketing_sdr_id)


def is_shared(account: MarketingFields) -> bool:
    return account.lead_origin != MARKETING and account.marketing_shared_at is not None


def in_marketing(account: MarketingFields) -> bool:
    """A Marketing Inbound account: marketing-only or shared."""
    return account.lead_origin == MARKETING or account.marketing_shared_at is not None


def marketing_owner_id(account: Owned, role: Role) -> uuid.UUID | None:
    """Who works the account for Marketing Inbound in this slot: a shared account's marketing pair, else its own."""
    if is_shared(account):
        return account.marketing_ae_id if role == "ae" else account.marketing_sdr_id
    return account.assigned_to_id if role == "ae" else account.sdr_id


def is_marketing_role(actor: Actor) -> bool:
    return actor.role in MARKETING_ROLES


def may_edit(actor: Actor, account: Owned) -> bool:
    """An admin; the account's AE or SDR, or a shared account's marketing AE or SDR; the marketing role on its accounts."""
    if actor.is_admin or (is_marketing_role(actor) and in_marketing(account)):
        return True
    return actor.user_id in (account.assigned_to_id, account.sdr_id, account.marketing_ae_id, account.marketing_sdr_id)
