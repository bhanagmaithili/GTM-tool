"""Putting a prospecting run in line for the tick, which starts it within a minute like any other Studio run."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import excluded, icp_verdict, not_a_fit
from gtm.modules.accounts.customers import customers_among
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs.vocabulary import ACCOUNT_MODES, FIX_SLOT, PARTNER_SLOT, PERSON_MODES, REVERIFY_AFTER, SLOT, SLOTS
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform import workspace
from gtm.platform.config import get_settings


def automatic_allowed() -> bool:
    """Runs nobody asked for by hand stay off outside production, as staging runs on a copy of its settings."""
    settings = get_settings()
    return settings.is_production or settings.sourcing_enable_nonprod_schedule


async def usable_slot(session: AsyncSession, mode: str = "new", section: str | None = None) -> StudioJobSlotRecord | None:
    """A partner account's people are found by Partnerships' own workflow, and only once an admin has turned it on."""
    key = PARTNER_SLOT if section == "partner" and mode not in PERSON_MODES else FIX_SLOT if mode in PERSON_MODES else SLOT
    slot = await session.get(StudioJobSlotRecord, key)
    return slot if slot is not None and slot.ready else None


async def section_for(session: AsyncSession, company_id: uuid.UUID) -> str:
    """Whose prospecting finds a company's people: Partnerships' when asked from Partnerships, else its sourcing row's."""
    if workspace.current(session) == workspace.PARTNER:
        return "partner"
    found = await session.scalar(select(SourcingAccountRecord.section).where(SourcingAccountRecord.company_id == company_id, SourcingAccountRecord.is_test.is_(False)).limit(1))
    return found or "sales"


async def _active(session: AsyncSession, company_id: uuid.UUID, mode: str, contact_id: uuid.UUID | None) -> StudioRunRecord | None:
    conditions = [
        StudioRunRecord.job_slot.in_(SLOTS), StudioRunRecord.status.in_(ACTIVE_RUN_STATES), StudioRunRecord.request["company_id"].astext == str(company_id), StudioRunRecord.request["mode"].astext == mode,
    ]  # fmt: skip
    if contact_id:
        conditions.append(StudioRunRecord.request["contact_id"].astext == str(contact_id))
    return await session.scalar(select(StudioRunRecord).where(*conditions).limit(1))


async def queue_run(
    session: AsyncSession, slot: StudioJobSlotRecord, company_id: uuid.UUID, mode: str, now: datetime, *, section: str | None = None, contact_id: uuid.UUID | None = None, started_by: uuid.UUID | None = None, due: datetime | None = None,
    extra: dict[str, str] | None = None,
) -> StudioRunRecord | None:  # fmt: skip
    """Line up one run. Asking twice for the same thing gets the one already going, so this returns None. The caller commits."""
    if await _active(session, company_id, mode, contact_id):
        return None
    if section == "partner" and mode in ACCOUNT_MODES and slot.key != PARTNER_SLOT:
        return None  # A partner account's people are only ever found by Partnerships' own workflow (12 Nov): it waits, never goes to Sales'.
    company = await session.get(AccountRecord, company_id)
    if company is None or company.deleted_at is not None:
        return None
    # An account that has already bought isn't searched for people on its own; a rep asking by hand still can.
    if mode in ACCOUNT_MODES and started_by is None and await customers_among(session, [company_id]):
        return None
    # No account is searched for people before it has its ICP verdict, nor once it's Not a fit (spec 51.2).
    if mode in ACCOUNT_MODES and (await icp_verdict.is_gated(session, company_id) or company.account_status == not_a_fit.STATUS):
        return None
    # Nor an excluded company (a competitor, a partner-led one): Sales' people search never runs on it. Partnerships' own workflow is not asked.
    if mode in ACCOUNT_MODES and section in (None, workspace.SALES) and await excluded.code_of(session, company_id):
        return None
    request = {"mode": mode, "company_id": str(company_id), "company_name": company.name, **({"contact_id": str(contact_id)} if contact_id else {}), **(extra or {})}
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section=section, is_test=False, started_by_id=started_by, queued_at=due or now, counts={"company": company.name}, skipped=[], request=request)
    session.add(run)
    if mode in ACCOUNT_MODES:
        company.prospect_state, company.prospect_error = "finding", None
    return run


async def on_assignment(session: AsyncSession, row: SourcingAccountRecord, now: datetime) -> StudioRunRecord | None:
    """A rep is about to work this account: its people are checked again if that was a while ago, and found if they never were."""
    if row.company_id is None or not automatic_allowed():
        return None
    slot = await usable_slot(session, section=row.section)
    company = await session.get(AccountRecord, row.company_id)
    if slot is None or company is None:
        return None
    if company.prospected_at is None:
        return await queue_run(session, slot, company.id, "new", now, section=row.section)
    if now - company.prospected_at > REVERIFY_AFTER:
        return await queue_run(session, slot, company.id, "reverify", now, section=row.section)
    return None
