"""Whether an account has the people it needs before it goes to a rep: three ready, with an economic buyer and a champion."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospect_runs.vocabulary import MIN_READY
from gtm.modules.prospects.models import ProspectRecord

_p = ProspectRecord


@dataclass
class Readiness:
    ready: int = 0
    pending: int = 0
    buyer: bool = False
    champion: bool = False

    @property
    def complete(self) -> bool:
        return self.ready >= MIN_READY and self.buyer and self.champion

    @property
    def missing(self) -> list[str]:
        gaps = []
        if not self.buyer:
            gaps.append("an economic buyer")
        if not self.champion:
            gaps.append("a champion")
        if self.ready < MIN_READY:
            more = MIN_READY - self.ready
            gaps.append(f"{more} more ready {'contact' if more == 1 else 'contacts'}")
        return gaps


async def for_companies(session: AsyncSession, company_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, Readiness]:
    wanted = {company_id for company_id in company_ids if company_id}
    found: dict[uuid.UUID, Readiness] = {company_id: Readiness() for company_id in wanted}
    if not wanted:
        return found
    rows = await session.execute(
        select(_p.company_id, _p.prospect_status, _p.buying_role, func.count())
        .where(_p.company_id.in_(wanted), _p.prospect_status.in_(("ready", "pending_review")), _p.do_not_contact.is_(False))
        .group_by(_p.company_id, _p.prospect_status, _p.buying_role)
    )
    for company_id, status, role, count in rows.all():
        state = found[company_id]
        if status == "pending_review":
            state.pending += count
            continue
        state.ready += count
        state.buyer = state.buyer or role == "economic_buyer"
        state.champion = state.champion or role == "champion"
    return found
