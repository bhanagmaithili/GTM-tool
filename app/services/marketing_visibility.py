"""Which Marketing Inbound accounts also show in Account Sourcing / Prospecting.

Marketing accounts normally live only on the Marketing Inbound page. The exception
is an account that was MOVED over from Account Sourcing, was created before October 2026,
and an SDR had worked: an SDR
is assigned on the account, an SDR owns one of its prospects, or an SDR has logged an
activity on one of its prospects. Those accounts show in BOTH views, so the SDR's
working list doesn't vanish when the account is marked as marketing. An account created
fresh as marketing is purely marketing, whoever is assigned to it later. Automatic: it
follows the data, there is no flag to set.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import aliased

from app.models.activity import Activity
from app.models.company import Company
from app.models.contact import Contact
from app.models.user import User


def company_has_sdr_involvement():
    """SQL condition on ``Company``: an SDR has been involved with the account."""
    # Own aliases for the account's prospects: the prospect list already has an outer
    # `Contact`, which must not be mistaken for the account's prospects here.
    owned = aliased(Contact)
    worked = aliased(Contact)
    sdr_owns_prospect = exists(
        select(1).select_from(owned).where(owned.company_id == Company.id, owned.sdr_id.is_not(None))
    )
    sdr_logged_activity = exists(
        select(1)
        .select_from(Activity)
        .join(worked, Activity.contact_id == worked.id)
        .join(User, User.id == Activity.created_by_id)
        .where(worked.company_id == Company.id, func.lower(User.role) == "sdr")
    )
    return or_(Company.sdr_id.is_not(None), sdr_owns_prospect, sdr_logged_activity)


# Accounts created on or after this date are the marketing push's own accounts: they count
# as fresh marketing accounts even when they were moved, because any SDR work on them is
# recent, not the long-standing sourcing history the both-views rule exists to protect.
FRESH_MARKETING_CUTOFF = datetime(2026, 10, 1)


def worked_marketing_account():
    """A marketing account that came over from Account Sourcing long ago and has SDR involvement.

    Only MOVED accounts created before ``FRESH_MARKETING_CUTOFF`` qualify
    (``marketing_moved_at`` is set by the move). An account created fresh as marketing, or
    created from the October push on, is purely marketing: an SDR assigned to it
    afterwards does not make it an Account Sourcing account.
    """
    return and_(
        Company.marketing_moved_at.is_not(None),
        Company.created_at < FRESH_MARKETING_CUTOFF,
        company_has_sdr_involvement(),
    )


def not_marketing_only_account():
    """Account lists: not a marketing account, or a moved marketing account an SDR has worked."""
    return or_(
        Company.lead_origin.is_(None),
        Company.lead_origin != "marketing",
        worked_marketing_account(),
    )
