"""Who's already a customer: an account with a live deal at Closed Won.

It's worked out from the deals, so nothing is stored, and a deal that churns or reopens takes the word away by itself.
Nothing starts prospecting or a campaign on a customer by itself; a rep still can, by choosing to.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import Select, String, column, exists, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.dealcycle.vocabulary import WON_STAGE
from gtm.platform import workspace

_deals = workspace.table("deals", column("company_id", UUID(as_uuid=True)), column("stage", String), column("deleted_at"))
_won = (_deals.c.stage == WON_STAGE, _deals.c.deleted_at.is_(None))


def customer_accounts() -> Select:
    """Every customer's account, as one uncorrelated IN list."""
    return select(_deals.c.company_id).where(*_won)


def is_customer(account_id: object) -> ColumnElement[bool]:
    """Whether this account, a column or a value, is a customer."""
    return exists().where(_deals.c.company_id == account_id, *_won)


async def customers_among(session: AsyncSession, account_ids: Iterable[uuid.UUID | None]) -> set[uuid.UUID]:
    wanted = {account_id for account_id in account_ids if account_id}
    if not wanted:
        return set()
    return set(await session.scalars(select(_deals.c.company_id).where(_deals.c.company_id.in_(wanted), *_won).distinct()))
