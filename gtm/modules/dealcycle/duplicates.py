"""Two open deals at one account that are not a labelled separate thread: John is told (one deal per account, Rakesh 10 Nov).

Found by account (an account merge that brings two deals together shows up here too). Told once a week while it stays so, by the bell and
the escalation email to John, with the deals named. A deal with a separate label is a deliberate thread and doesn't count. Nothing is changed.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.dealcycle import store, tell
from gtm.modules.dealcycle.closed import closed_stages
from gtm.modules.deals.models import DealRecord
from gtm.platform.identity import UserRecord

HOUR = 15  # UTC, the morning in the US; the minute loop only does this in the first minutes of that hour


async def tick(session: AsyncSession, now: datetime) -> int:
    """How many accounts John was told about."""
    if now.hour != HOUR or now.minute >= 5:
        return 0
    settings = await store.settings_of(session)
    if not settings.john_email:
        return 0
    shut = await closed_stages(session)
    doubled = select(DealRecord.company_id).where(DealRecord.company_id.is_not(None), DealRecord.pipeline_type == "deal", DealRecord.deleted_at.is_(None), DealRecord.stage.not_in(shut), DealRecord.separate_label.is_(None)).group_by(DealRecord.company_id).having(func.count() > 1)
    john = await session.scalar(select(UserRecord).where(UserRecord.email == settings.john_email).limit(1))
    sent = 0
    week = f"{now.isocalendar().year}-{now.isocalendar().week}"
    for account_id in (await session.scalars(doubled)).all():
        dedupe = f"duplicate-deals:{account_id}:{week}"
        if john is not None and await session.scalar(select(tell._bell.c.id).where(tell._bell.c.user_id == john.id, tell._bell.c.dedup_key == dedupe).limit(1)):
            continue  # told already this week
        deals = (await session.scalars(select(DealRecord).where(DealRecord.company_id == account_id, DealRecord.pipeline_type == "deal", DealRecord.deleted_at.is_(None), DealRecord.stage.not_in(shut), DealRecord.separate_label.is_(None)).order_by(DealRecord.created_at))).all()
        account = await session.get(AccountRecord, account_id)
        body = f"{account.name if account else 'An account'} has {len(deals)} open deals and none is a labelled separate deal: " + "; ".join(deal.name for deal in deals) + ". Merge them, or label the ones that are separate."
        await tell.escalate(session, settings.john_email, deals[0], body, now, dedupe=dedupe)
        sent += 1
    await session.commit()
    return sent
