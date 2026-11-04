"""A domain a deleted account still holds, and two runs creating the same account at once.

``ix_companies_domain`` (migration 001) is unique on every row, deleted ones included, so a domain whose account was deleted
can't be given to a new one. Creating it again takes the deleted account back instead: the same row, live again, with its
history. Only the account comes back; deals and tasks deleted with it stay deleted. A merged-away account isn't taken back:
its domain belongs to the winner (an alias), which the live lookup already finds.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import icp_verdict
from gtm.modules.accounts.models import AccountRecord


async def deleted_holding(session: AsyncSession, domains: list[str]) -> dict[str, AccountRecord]:
    """Deleted, not merged, accounts whose primary domain is one of these, keyed by lower-case domain."""
    wanted = sorted({d.strip().lower() for d in domains if d and d.strip()})
    if not wanted:
        return {}
    rows = await session.scalars(
        select(AccountRecord).where(AccountRecord.deleted_at.is_not(None), AccountRecord.merged_into_id.is_(None), func.lower(AccountRecord.domain).in_(wanted)).with_for_update()
    )  # fmt: skip
    return {row.domain.lower(): row for row in rows}


def take_back(account: AccountRecord, source: str, facts: dict[str, Any], now: datetime, *, qualified: bool) -> None:
    """The deleted account is live again, with what this source found, as a new one would be."""
    account.deleted_at = None
    account.enrichment_sources = {**(account.enrichment_sources or {}), source: facts}
    if qualified:
        account.icp_check = None
    elif account.icp_verdict is None:
        account.icp_check = icp_verdict.NEEDED
    account.updated_at = now


async def inserted(session: AsyncSession, account: AccountRecord) -> bool:
    """Add the account, or not if another run took its domain in the meantime: that one is then the account."""
    try:
        async with session.begin_nested():
            session.add(account)
    except IntegrityError:
        return False
    return True
