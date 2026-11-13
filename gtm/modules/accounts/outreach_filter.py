"""The Accounts list's Outreach filter, and who at an account is free to be added to a campaign."""
from __future__ import annotations

from sqlalchemy import and_, column, exists, or_, select, table
from sqlalchemy.dialects.postgresql import UUID

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach.pause_models import AccountHoldRecord
from gtm.modules.sequences.holds import in_force
from gtm.modules.timeline.pace import late_before
from gtm.modules.timeline.rollup import account_rollup
from gtm.platform.types import utc_now_naive

IDLE_PARKED = ("not_a_fit", "dnd", "cold", "reach_out_later")

_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("title"))
_enrollments = table("enrollments", column("contact_id", UUID))


def free_people(company_id):
    """The people at an account who have never been in a sequence: no enrollment of any status."""
    return and_(_contacts.c.company_id == company_id, ~exists().where(_enrollments.c.contact_id == _contacts.c.id))


def has_free_people(company_id):
    return exists().where(free_people(company_id))


def has_person_titled(company_id, titles=(), contains=None):
    """Accounts with at least one person whose job title is one of these (any case) or has these words (prospects/designation.py)."""
    from gtm.modules.prospects.designation import clause

    title = clause(_contacts.c.title, titles, contains)
    return exists().where(_contacts.c.company_id == company_id, title) if title is not None else None


def outreach_clause(status: str):
    """Not started counts as on time: nothing's overdue on it either."""
    from gtm.modules.accounts.repo import has_open_deal

    if status == "people_free":
        # Someone here is in no sequence, so there is somebody to add (13 Nov 2026).
        return has_free_people(AccountRecord.id)
    accounts = account_rollup(late_before(utc_now_naive())).subquery()
    if status == "none":
        return AccountRecord.id.not_in(select(accounts.c.company_id))
    if status == "idle":
        # No campaign was ever set up, and nothing is parked, held or on a live deal: the accounts a rep still has to start (10 Nov 2026).
        held = select(AccountHoldRecord.company_id).where(*in_force(utc_now_naive().date()))
        return and_(AccountRecord.id.not_in(select(accounts.c.company_id)), AccountRecord.id.not_in(held), ~has_open_deal(), or_(AccountRecord.account_status.is_(None), AccountRecord.account_status.not_in(IDLE_PARKED)))
    wanted = ("on_time", "not_started") if status == "on_time" else (status,)
    return AccountRecord.id.in_(select(accounts.c.company_id).where(accounts.c.status.in_(wanted)))
