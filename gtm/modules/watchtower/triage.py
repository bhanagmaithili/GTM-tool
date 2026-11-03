"""What waits for a person: new account candidates from Signado, and Sales Navigator signals that match nothing."""
from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.watchtower.matching import excluded_companies
from gtm.modules.watchtower.schemas import Attached, TriagePage, TriageRow
from gtm.modules.watchtower.signado import crm_company
from gtm.platform.errors import Conflict, NotFound

_s = IntentSignalRecord
TriageList = Literal["candidate", "unmatched"]
NOT_IN_CRM = "Not in the CRM yet."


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


async def attach(session: AsyncSession, signal_id: uuid.UUID) -> Attached:
    """Annie's Add as account: once the company is an account, this candidate, and any others for the same company, move onto it.

    A company not in the CRM yet is added first, the usual way (Account Sourcing's manual add). One marked do not target is refused.
    """
    row = await session.get(_s, signal_id)
    if row is None or row.triage != "candidate":
        raise NotFound("That isn't on the list.")
    domain = root_domain(row.domain) if row.domain else ""
    account_id = await crm_company(session, domain, row.company_name)
    if account_id is None:
        raise NotFound(NOT_IN_CRM)
    account = await session.get(AccountRecord, account_id)
    if await excluded_companies(session, {account_id}):
        raise Conflict(f"{account.name} is marked do not target, so its signal wasn't moved onto it.")
    same = _s.domain == row.domain if row.domain else func.lower(_s.company_name) == (row.company_name or "").lower()
    moved = (await session.execute(
        update(_s).where(_s.triage == "candidate", or_(_s.id == row.id, same)).values(company_id=account_id, domain=account.domain, triage=None).execution_options(synchronize_session=False)
    )).rowcount  # fmt: skip
    await session.commit()
    return Attached(account_id=account_id, account_name=account.name, moved=moved or 0)
