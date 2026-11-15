"""Pipeline filters that only Partnerships uses: a deal's partner by the tags on its account's partner row (Partnerships batch 2b, A8)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.accounts.partner_vocabulary import MOVED_TO_SALES
from gtm.modules.deals.filters import DealFilters
from gtm.platform import workspace


async def company_ids(session: AsyncSession, f: DealFilters) -> set[uuid.UUID] | None:
    """The accounts the partner tags allow, or None when none were asked for (Sales never asks, so its board is untouched)."""
    if not (f.partner_types or f.platforms or f.tiers):
        return None
    stmt = select(W.company_id).where(W.workspace == workspace.PARTNER, func.coalesce(W.status, "") != MOVED_TO_SALES)
    # A tag list holds several: a partner matches when it has any of the ones asked for.
    for column, wanted in ((W.partner_types, f.partner_types), (W.platforms, f.platforms)):
        if wanted:
            stmt = stmt.where(or_(*(column.contains([value]) for value in wanted)))
    if f.tiers:
        stmt = stmt.where(W.tier.in_(list(f.tiers)))
    return set((await session.scalars(stmt)).all())
