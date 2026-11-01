"""What the agents and captured signals say about a prospect and their account, for the prospect's page.

The account's research comes from the Sourcing Qualifier and its score from the Intent agent, so these stay empty until
those have looked at it. The older account brief and call prep are a different thing, and keep their own label on the page.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Column, MetaData, Table, or_, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.intent.models import IntentAlertRecord, IntentScoreRecord, IntentSignalRecord, IntentWatchRecord
from gtm.modules.prospect_runs.payload import latest_research
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.schemas import IntelDeal, IntelEvent, IntelIntent, IntelResearch, IntelSignal, ProspectIntel
from gtm.modules.sourcing.queue_fields import latest_signals

SIGNAL_WINDOW = timedelta(days=90)
MAX_SIGNALS = 8
MAX_EVENTS = 5
_deal_contacts = Table("deal_contacts", MetaData(), Column("deal_id", UUID(as_uuid=True)), Column("contact_id", UUID(as_uuid=True)))


def _text(value: Any) -> str | None:
    return str(value).strip() or None if isinstance(value, (str, int, float)) else None


async def _research(session: AsyncSession, account: AccountRecord) -> IntelResearch | None:
    row = await latest_research(session, account.id)
    # A row moved over from the old Backlog has no research, and its fit is the old score.
    if row is None or not isinstance(row.research, dict) or not row.research:
        return None
    research = row.research
    return IntelResearch(
        verdict=row.verdict or _text(research.get("verdict")), tier=row.tier, icp_fit=row.icp_fit, intent=row.intent, motion=row.motion, lead_package=row.lead_package, reason=_text(research.get("reason")),
        icp_why=_text(research.get("icp_why")), intent_why=_text(research.get("intent_why")), signals=latest_signals(research)[:5], researched_at=row.updated_at,
    )  # fmt: skip


async def _intent(session: AsyncSession, account: AccountRecord) -> IntelIntent | None:
    watch = await session.scalar(select(IntentWatchRecord).where(or_(IntentWatchRecord.company_id == account.id, IntentWatchRecord.domain == account.domain)).limit(1))
    if watch is None or (watch.last_checked_at is None and watch.last_score is None):
        return None
    trend = await session.scalar(select(IntentScoreRecord.trend).where(IntentScoreRecord.domain == watch.domain).order_by(IntentScoreRecord.created_at.desc()).limit(1))
    alert = await session.scalar(select(IntentAlertRecord.title).where(IntentAlertRecord.domain == watch.domain, IntentAlertRecord.status == "open").order_by(IntentAlertRecord.created_at.desc()).limit(1))
    return IntelIntent(score=watch.last_score, trend=trend, segment=watch.segment, checked_at=watch.last_checked_at, alert=alert)


async def recent_signals(session: AsyncSession, prospect: ProspectRecord, account: AccountRecord | None, now: datetime, limit: int = MAX_SIGNALS) -> list[IntelSignal]:
    """The last 90 days, newest first, with anything about the person ahead of what's about their company."""
    who = [IntentSignalRecord.contact_id == prospect.id]
    if account is not None:
        who.append(IntentSignalRecord.company_id == account.id)
        if account.domain:
            who.append(IntentSignalRecord.domain == account.domain)
    rows = (await session.scalars(
        select(IntentSignalRecord).where(or_(*who), IntentSignalRecord.created_at >= now - SIGNAL_WINDOW, or_(IntentSignalRecord.triage.is_(None), IntentSignalRecord.triage != "dismissed"))
        .order_by(IntentSignalRecord.created_at.desc()).limit(40)
    )).all()  # fmt: skip
    ordered = sorted(rows, key=lambda row: row.contact_id != prospect.id)[:limit]
    return [
        IntelSignal(source=row.source, type=row.type, polarity=row.polarity, is_trigger=bool(row.is_trigger), detail=row.detail, person=row.person, about_them=row.contact_id == prospect.id, date=row.date, url=row.source_url, seen_at=row.created_at)
        for row in ordered
    ]  # fmt: skip


async def _open_deals(session: AsyncSession, prospect: ProspectRecord, account: AccountRecord) -> list[IntelDeal]:
    pipeline = await stages.load(session)
    deals = (await session.scalars(select(DealRecord).where(DealRecord.company_id == account.id, DealRecord.deleted_at.is_(None), DealRecord.stage.not_in(pipeline.closed_ids)).order_by(DealRecord.updated_at.desc().nulls_last()))).all()
    if not deals:
        return []
    linked = set(await session.scalars(select(_deal_contacts.c.deal_id).where(_deal_contacts.c.contact_id == prospect.id, _deal_contacts.c.deal_id.in_([deal.id for deal in deals]))))
    return [IntelDeal(id=deal.id, name=deal.name, stage=pipeline.label(deal.stage), on_deal=deal.id in linked) for deal in deals]


async def _events(session: AsyncSession, account: AccountRecord) -> list[IntelEvent]:
    rows = await session.execute(
        select(EventParticipationRecord, EventRecord).join(EventRecord, EventRecord.id == EventParticipationRecord.event_id)
        .where(EventParticipationRecord.company_id == account.id, EventParticipationRecord.confirmed.is_(True), EventParticipationRecord.rejected.is_(False)).order_by(EventRecord.date_start.desc().nulls_last()).limit(MAX_EVENTS)
    )  # fmt: skip
    return [IntelEvent(name=event.name, date=event.date_start.isoformat() if event.date_start else None, role=item.role, edition_year=item.edition_year, url=item.source_url) for item, event in rows.all()]


async def for_prospect(session: AsyncSession, prospect: ProspectRecord, now: datetime) -> ProspectIntel:
    account = await session.get(AccountRecord, prospect.company_id) if prospect.company_id else None
    if account is None or account.deleted_at is not None:
        return ProspectIntel(research=None, intent=None, signals=await recent_signals(session, prospect, None, now), events=[], deals=[])
    return ProspectIntel(research=await _research(session, account), intent=await _intent(session, account), signals=await recent_signals(session, prospect, account, now), events=await _events(session, account), deals=await _open_deals(session, prospect, account))
