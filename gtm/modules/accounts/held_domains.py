"""A domain a deleted account still holds, and two runs creating the same account at once.

``ix_companies_domain`` (migration 001) is unique on every row, deleted ones included, so a domain whose account was deleted
can't be given to a new one. Someone deleted that account, and that decision stays: nothing is created and nothing comes back,
the domain is skipped and logged. A merged-away account's domain belongs to the winner (an alias), which the live lookup finds.
"""
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord

logger = logging.getLogger(__name__)


async def deleted_holding(session: AsyncSession, domains: list[str]) -> set[str]:
    """Lower-case domains held by a deleted, not merged, account. Each is logged as skipped."""
    wanted = sorted({d.strip().lower() for d in domains if d and d.strip()})
    if not wanted:
        return set()
    held = set((await session.scalars(
        select(func.lower(AccountRecord.domain)).where(AccountRecord.deleted_at.is_not(None), AccountRecord.merged_into_id.is_(None), func.lower(AccountRecord.domain).in_(wanted))
    )).all())  # fmt: skip
    for domain in sorted(held):
        logger.info("skipped: %s was deleted", domain)
    return held


async def inserted(session: AsyncSession, account: AccountRecord) -> bool:
    """Add the account, or not if another run took its domain in the meantime: that one is then the account."""
    try:
        async with session.begin_nested():
            session.add(account)
    except IntegrityError:
        logger.info("skipped: %s was created by another run", account.domain)
        return False
    return True
