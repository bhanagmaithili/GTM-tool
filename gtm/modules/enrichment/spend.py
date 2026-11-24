"""What Apollo costs, so a dry run can't understate it and a burst is noticed within the hour (11 Nov: a requeue of 31 accounts planned 186 credits and spent about 472).

Apollo fills an email (1 credit) and a phone (5) for each contact of Director and above, so the cost of an account follows how many people it has, not the account.
``per_account`` reads what the last 30 days of runs really spent per account (typical) and the most an account could cost (worst: a full target of people, each email and phone).
``check`` is a tick step: past the day's alert level it tells the provider-failure alert people once, and it never blocks anything.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.enrichment import providers
from gtm.modules.enrichment.models import EnrichmentSettingsRecord, ProviderCallRecord
from gtm.modules.notifications import events as notification_events
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.prospect_runs.vocabulary import SLOT, TARGET_COUNT
from gtm.modules.sourcing.models import StudioRunRecord

ALERT_KEY = providers.ALERT_KEY
DEFAULT_DAILY_ALERT = 600
FALLBACK_TYPICAL = 15
WORST_PER_ACCOUNT = TARGET_COUNT * (providers.CREDITS["email"] + providers.CREDITS["phone"])


async def per_account(session: AsyncSession, now: datetime) -> tuple[int, int]:
    """(typical, worst) Apollo credits for one account's prospecting run: what recent runs that used Apollo spent per account, and a full target of people at an email and a phone each."""
    since = now - timedelta(days=30)
    spent = (await session.execute(
        select(ProviderCallRecord.run_id, func.sum(ProviderCallRecord.credits)).where(ProviderCallRecord.provider == "apollo", ProviderCallRecord.at >= since, ProviderCallRecord.run_id.is_not(None)).group_by(ProviderCallRecord.run_id)
    )).all()  # fmt: skip
    credits = {run_id: int(total or 0) for run_id, total in spent}
    if not credits:
        return FALLBACK_TYPICAL, WORST_PER_ACCOUNT
    runs = (await session.execute(select(StudioRunRecord.id, StudioRunRecord.request).where(StudioRunRecord.id.in_(list(credits)), StudioRunRecord.job_slot == SLOT))).all()
    accounts = sum(max(1, len((request or {}).get("company_ids") or [])) for _, request in runs)
    total = sum(credits[run_id] for run_id, _ in runs)
    return (max(1, round(total / accounts)) if accounts else FALLBACK_TYPICAL), WORST_PER_ACCOUNT


async def daily_alert_level(session: AsyncSession) -> int:
    row = await session.get(EnrichmentSettingsRecord, 1)
    value = (row.blocked or {}).get(ALERT_KEY) if row is not None else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else DEFAULT_DAILY_ALERT


async def credits_last_24_hours(session: AsyncSession, now: datetime, provider: str = "apollo") -> int:
    return int(await session.scalar(select(func.coalesce(func.sum(ProviderCallRecord.credits), 0)).where(ProviderCallRecord.provider == provider, ProviderCallRecord.at >= now - timedelta(hours=24))) or 0)


async def check(session: AsyncSession, now: datetime) -> int:
    """Tell the alert people once a day when the last 24 hours of Apollo spend passed the alert level. Returns 1 if it told."""
    level = await daily_alert_level(session)
    spent = await credits_last_24_hours(session, now)
    if spent < level:
        return 0
    key = f"provider:spend:{now.date()}:apollo"
    if await session.scalar(select(NotificationSendRecord.id).where(NotificationSendRecord.dedupe_key == key).limit(1)) is not None:
        return 0
    settings = await providers.load_settings(session)
    problem = f"Apollo has spent about {spent} credits in the last 24 hours, over the alert level of {level}. Nothing is stopped: this is to be noticed."
    return await notification_events.provider_problem(session, "apollo", problem, None, key, settings.alert_emails, now)
