"""Who decides a prospect waiting for review (spec 51.4): one person, and only they see it as a to-do.

* The rep whose Retry prospecting found them (``review_owner_id``), whatever their role.
* Otherwise the account's AE, or its SDR when there's no AE (Rakesh, 4 Nov: one decider, so nothing shows to two people).
* An account nobody owns yet: the reviewers, Annie (anyone holding a sourcing review capability) and admins.

Admins and reviewers can still act on any of them; it's just not on their list. Nothing of an account still waiting for its
ICP verdict, or parked as Not a fit, shows to anyone.
"""
from __future__ import annotations

import uuid

from sqlalchemy import and_, case, func, or_, true, false
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts import icp_verdict
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import Actor

WAITING = "pending_review"
REVIEWING = ("review_sales_sourcing", "review_partner_sourcing")  # may act on any waiting prospect
SALES_REVIEWER = "review_sales_sourcing"  # sees the unowned ones as a to-do (Rakesh, 4 Nov: Annie is this, plus admins)


def is_reviewer(actor: Actor) -> bool:
    return not actor.impersonated_by and (actor.is_admin or any(actor.can(capability) for capability in REVIEWING))


def reviews_sales(actor: Actor) -> bool:
    return not actor.impersonated_by and (actor.is_admin or actor.can(SALES_REVIEWER))


def decider(p=ProspectRecord, a=AccountRecord) -> ColumnElement:
    """The decider's user id, NULL when it's the reviewers. Needs the account joined (outer) as ``a``."""
    return func.coalesce(p.review_owner_id, case((p.company_id.is_(None), func.coalesce(p.assigned_to_id, p.sdr_id)), else_=func.coalesce(a.assigned_to_id, a.sdr_id)))


def decider_of(contact: ProspectRecord, account: AccountRecord | None) -> uuid.UUID | None:
    if contact.review_owner_id:
        return contact.review_owner_id
    if account is None:
        return contact.assigned_to_id or contact.sdr_id
    return account.assigned_to_id or account.sdr_id


def in_queue(a=AccountRecord) -> ColumnElement[bool]:
    """The account lets its people into a queue: it has its verdict and isn't parked."""
    return and_(icp_verdict.not_gated(a), or_(a.account_status.is_(None), a.account_status.not_in(INACTIVE_STATUSES)))


def shows_to(viewer: Actor, p=ProspectRecord, a=AccountRecord) -> ColumnElement[bool]:
    """Waiting prospects this person decides. Needs the account joined (outer) as ``a``."""
    who = decider(p, a)
    theirs = or_(who == viewer.user_id, and_(who.is_(None), true() if reviews_sales(viewer) else false()))
    return and_(p.prospect_status == WAITING, or_(p.company_id.is_(None), in_queue(a)), theirs)


def may_review(actor: Actor, contact: ProspectRecord, account: AccountRecord | None) -> bool:
    if actor.impersonated_by:
        return False
    return is_reviewer(actor) or actor.user_id == decider_of(contact, account)
