"""An account's own ICP verdict, and whether it still needs one before it's prospected (spec 51.2 step 1).

Accounts from Sales Sourcing already carry a verdict on their sourcing row. Anything else (a CSV upload, an import, a rep
adding it) arrives with ``icp_check`` = needed: no prospecting run starts for it, and none of its people show in a queue,
until it has a verdict, from the Sourcing 3 qualifier (``sourcing.qualify``, off until an admin turns it on) or set by
hand by an admin or Annie. A Non-target verdict makes the account Not a fit (accounts/not_a_fit.py).

Accounts from before 51 have NULL and aren't asked again (Rakesh, 4 Nov: grandfathered), except those the prospect CSV
upload flagged ``pending_icp_review`` that have nothing to show they were ever qualified or worked: no sourcing verdict,
live deal, meeting or win. That's worked out on read, so no existing row is rewritten.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, String, and_, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts import motion as account_motion
from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.customers import customer_accounts
from gtm.modules.accounts.lifecycle import _meeting_accounts, open_deal_accounts
from gtm.modules.accounts.models import AccountRecord
from gtm.platform.errors import Unprocessable

NEEDED, CHECKING, DONE, FAILED = "needed", "checking", "done", "failed"
WAITING = (NEEDED, CHECKING, FAILED)
VERDICTS = ("Target", "Needs review", "Non-target")  # sourcing/vocabulary.py, which this module mustn't import
NON_TARGET = "Non-target"
MOTIONS = ("M1", "M2", "M3", "M4", "M5")
TIERS = ("A", "B", "C")
UPLOAD_FLAG = "pending_icp_review"

_sourcing = table("sourcing_accounts", column("company_id", UUID), column("verdict", String), column("is_test", Boolean))


def _ever_qualified_or_worked(a=AccountRecord) -> ColumnElement[bool]:
    verdicts = select(_sourcing.c.company_id).where(_sourcing.c.verdict.is_not(None), _sourcing.c.company_id.is_not(None), _sourcing.c.is_test.is_(False))
    return or_(a.id.in_(verdicts), a.id.in_(open_deal_accounts()), a.id.in_(customer_accounts()), a.id.in_(_meeting_accounts()))


def gated(a=AccountRecord) -> ColumnElement[bool]:
    """True while the account still needs a verdict: no prospecting, and none of its people in any queue."""
    # Every part is NULL-safe, so ``~gated()`` is true for an account with nothing set.
    flagged = and_(a.icp_check.is_(None), func.coalesce(a.enrichment_sources.op("->>")(UPLOAD_FLAG), "") == "true", ~func.coalesce(_ever_qualified_or_worked(a), False))
    return or_(func.coalesce(a.icp_check, "").in_(WAITING), flagged)


def not_gated(a=AccountRecord) -> ColumnElement[bool]:
    return ~gated(a)


async def is_gated(session: AsyncSession, account_id: uuid.UUID | None) -> bool:
    if account_id is None:
        return False
    return bool(await session.scalar(select(gated()).where(AccountRecord.id == account_id)))


def needs_check(account: AccountRecord) -> None:
    """A new account that didn't come from Sales Sourcing: no verdict yet."""
    if account.icp_verdict is None:
        account.icp_check = NEEDED


async def set_verdict(
    session: AsyncSession, account: AccountRecord, verdict: str, *, motion: str | None, tier: str | None, reason: str | None, by: uuid.UUID | None, now: datetime, park: bool = True
) -> int:
    """Stores the verdict and lets the account through. Non-target makes it Not a fit (unless ``park`` is off: a returning
    account's Non-target is only recorded, Rakesh, 5 Nov); returns how many prospects that rejected."""
    if verdict not in VERDICTS:
        raise Unprocessable(f"The verdict is one of {', '.join(VERDICTS)}.")
    if motion is not None and motion not in MOTIONS:
        raise Unprocessable(f"The motion is one of {', '.join(MOTIONS)}.")
    if tier is not None and tier not in TIERS:
        raise Unprocessable(f"The tier is one of {', '.join(TIERS)}.")
    reason = " ".join((reason or "").split())[:2000] or None
    account.icp_verdict, account.icp_motion, account.icp_verdict_tier, account.icp_reason = verdict, motion, tier, reason
    account.icp_check, account.icp_checked_at, account.icp_checked_by_id, account.updated_at = DONE, now, by, now
    await account_motion.copy_from_verdict(session, account, motion, by, now)  # a Sales account with no motion takes the verdict's (never over an existing one)
    if verdict != NON_TARGET or not park:
        return 0
    return await not_a_fit.mark(session, account, f"{verdict}{f': {reason}' if reason else ''}", by, now)
