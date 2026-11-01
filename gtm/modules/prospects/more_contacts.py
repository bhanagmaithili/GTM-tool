"""A rep asking for more people at an account: one Prospecting Agent run, started the way the backlog's Find contacts starts one."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES, UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospect_runs.schemas import FindStarted
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

# Each run spends MoltSets credits, and the people found a few hours ago haven't changed.
ASK_AGAIN_AFTER = timedelta(days=1)


async def ask(session: AsyncSession, actor: Actor, account_id: uuid.UUID, now: datetime) -> FindStarted:
    if actor.impersonated_by or not (actor.is_admin or actor.role in ("ae", "sdr")):
        raise Forbidden("Asking for more contacts is for AEs, SDRs and admins.")
    company = await session.get(AccountRecord, account_id)
    if company is None or company.deleted_at is not None:
        raise NotFound("This account doesn't exist or was deleted.")
    if (company.domain or "").endswith(UNRESOLVED_DOMAIN_SUFFIX):
        raise Unprocessable("This account has no real domain yet, so prospecting can't look for people there.")
    if (company.account_status or "").lower() in INACTIVE_STATUSES:
        raise Conflict("This account is parked, so it isn't being prospected.")
    if company.prospected_at is not None and now - company.prospected_at < ASK_AGAIN_AFTER:
        raise Conflict("Prospecting looked at this account in the last day. Check its people first, or ask again tomorrow.")
    slot = await queueing.usable_slot(session)
    if slot is None:
        raise Conflict("The prospecting slot is switched off or has no webhook. An admin can set it in Settings → Agents & Workflows.")
    section = await session.scalar(select(SourcingAccountRecord.section).where(SourcingAccountRecord.company_id == company.id, SourcingAccountRecord.is_test.is_(False)).limit(1))
    run = await queueing.queue_run(session, slot, company.id, "new", now, section=section, started_by=actor.user_id)
    await session.commit()
    return FindStarted(queued=run is not None, detail="Looking for more people. New contacts show up on the account in a few minutes." if run else "Someone's already finding this account's contacts.")
