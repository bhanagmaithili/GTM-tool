"""Which Marketing Inbound accounts also show in Account Sourcing / Prospecting.

Marketing accounts normally live only on the Marketing Inbound page. The exception
is an account an SDR has already worked: an SDR is assigned on the account, an SDR
owns one of its prospects, or an SDR has logged an activity on one of its prospects.
Those accounts (and their prospects) show in BOTH views, so the SDR's working list
doesn't vanish when the account is marked as marketing. Automatic: it follows the
data, there is no flag to set.
"""
from __future__ import annotations

from sqlalchemy import exists, func, or_, select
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


def not_marketing_only_account():
    """Account lists: not a marketing account, or a marketing account an SDR has worked."""
    return or_(
        Company.lead_origin.is_(None),
        Company.lead_origin != "marketing",
        company_has_sdr_involvement(),
    )
