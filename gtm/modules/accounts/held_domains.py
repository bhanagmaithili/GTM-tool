"""Two runs creating the same account at once.

A domain is unique among live accounts only (migration 114's ix_companies_lower_domain_unique; 275 dropped 001's
all-rows index), so a deleted account's domain goes to a new account and the deleted one stays deleted. A merged-away
account's domain belongs to the winner (an alias), which the live lookup finds.
"""
from __future__ import annotations

import logging

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord

logger = logging.getLogger(__name__)


async def inserted(session: AsyncSession, account: AccountRecord) -> bool:
    """Add the account, or not if another run took its domain in the meantime: that one is then the account."""
    try:
        async with session.begin_nested():
            session.add(account)
    except IntegrityError:
        logger.info("skipped: %s was created by another run", account.domain)
        return False
    return True
