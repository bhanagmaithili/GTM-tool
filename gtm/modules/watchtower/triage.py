"""What waits for a person: new account candidates from Signado, and Sales Navigator signals that match nothing."""
from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.watchtower.schemas import TriagePage, TriageRow
from gtm.platform.errors import NotFound

_s = IntentSignalRecord
TriageList = Literal["candidate", "unmatched"]


async def listed(session: AsyncSession, which: TriageList, limit: int, offset: int) -> TriagePage:
    counts = dict((await session.execute(select(_s.triage, func.count()).where(_s.triage.in_(("candidate", "unmatched"))).group_by(_s.triage))).tuples().all())
    rows = (await session.scalars(select(_s).where(_s.triage == which).order_by(_s.created_at.desc(), _s.id).limit(limit).offset(offset))).all()
    return TriagePage(
        items=[
            TriageRow(
                id=row.id, source=row.source, person=row.person, person_url=row.person_url, title=row.title, company_name=row.company_name, domain=row.domain, company_id=row.company_id, type=row.type, detail=row.detail, monitor=row.monitor,
                source_url=row.source_url, date=row.date, strength=row.strength, created_at=row.created_at,
            )
            for row in rows
        ],
        total=counts.get(which, 0), limit=limit, offset=offset, candidates=counts.get("candidate", 0), unmatched=counts.get("unmatched", 0),
    )  # fmt: skip


async def dismiss(session: AsyncSession, signal_id: uuid.UUID) -> None:
    """Off the list. The row stays, so the same lead arriving again doesn't bring it back."""
    row = await session.get(_s, signal_id)
    if row is None or row.triage not in ("candidate", "unmatched"):
        raise NotFound("That isn't on the list.")
    row.triage = "dismissed"
    await session.commit()
