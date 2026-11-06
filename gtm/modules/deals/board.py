"""The pipeline: every live deal with what the board needs, filtered and summarised."""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import meddpicc, owners, partner_filters, stage_notes
from gtm.modules.deals.filters import UNKNOWN_SOURCE, DealFilters, close_date_passed, matches, matches_engagement, needs_attention, no_meeting_date, region
from gtm.modules.deals.name_check import needs_a_look
from gtm.modules.deals.models import DealContactRecord, DealRecord
from gtm.modules.deals.schemas import AccountLink, CurrencyTotal, DealBoard, DealCard, FunnelBucket, LatestStageNote, PipelineSummary
from gtm.modules.engagement import service as engagement
from gtm.modules.engagement.schemas import EngagementBrief, EngagementCount
from gtm.modules.engagement.summary import STATES, Summary
from gtm.modules.intent import alerts as intent_alerts
from gtm.modules.meddpicc import readiness
from gtm.modules.meddpicc import requests as stage_requests
from gtm.modules.deals.stages import FUNNEL_KEYS, PipelineSettings
from gtm.modules.deals.stages import load as load_settings
from gtm.modules.deals.vocabulary import ENTITY
from gtm.platform import picklists
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

WEIGHTED_BUCKETS = ("active", "tofu", "mofu", "bofu")


def business_days_between(start: datetime | date, end: datetime | date) -> int:
    """Mon-Fri dates in [start, end), the legacy ``business_days_between``."""
    start_date = start.date() if isinstance(start, datetime) else start
    end_date = end.date() if isinstance(end, datetime) else end
    if end_date <= start_date:
        return 0
    weeks, remainder = divmod((end_date - start_date).days, 7)
    return weeks * 5 + sum(1 for offset in range(remainder) if (start_date.weekday() + offset) % 7 < 5)


def today_in(tz: str) -> date:
    try:
        zone = ZoneInfo(tz)
    except (KeyError, ValueError):
        zone = ZoneInfo("UTC")
    return datetime.now(zone).date()


@dataclass
class Card:
    """A deal row plus everything computed for it; filters read these attributes."""

    deal: DealRecord
    account_name: str | None
    owner: PersonRef | None
    sdr: PersonRef | None
    contact_count: int
    is_closed: bool
    days_in_stage: int
    stalled: bool
    stall_threshold_days: int | None
    shows_close_date: bool = False
    source_choice: str = UNKNOWN_SOURCE  # the Source filter's value: old values that aren't a source read as Unknown
    summary: Summary | None = None  # filters read it
    engagement: EngagementBrief | None = None  # the card shows it
    latest_note: LatestStageNote | None = None  # the card's tooltip
    blink: Any = None  # the alert the blinker's showing, if it should blink
    flags: dict[str, Any] = field(default_factory=dict)
    meddpicc_pending: list[str] = field(default_factory=list)  # what its stage asks of MEDDPICC that it doesn't have
    waiting_on_head_of_sales: bool = False  # a move the AE asked the Head of Sales to let through

    def __getattr__(self, name: str) -> Any:
        # Row attributes (stage, tags, next_step, ...) read straight through.
        return getattr(self.deal, name)

    @property
    def owner_id(self) -> uuid.UUID | None:
        return self.deal.assigned_to_id

    @property
    def priority(self) -> str | None:
        return self.deal.priority_tag

    @property
    def commit(self) -> bool:
        return bool(self.deal.commit_to_deal)

    @property
    def tags(self) -> list[str]:
        return [str(tag) for tag in self.deal.tags or [] if tag]


async def load_cards(session: AsyncSession, settings: PipelineSettings, *, account_id: uuid.UUID | None = None,
                     deal_id: uuid.UUID | None = None) -> list[Card]:  # fmt: skip
    owner, sdr = aliased(UserRecord), aliased(UserRecord)
    contacts = (
        select(DealContactRecord.deal_id, func.count().label("n")).group_by(DealContactRecord.deal_id).subquery()
    )
    stmt = (
        select(DealRecord, AccountRecord.name, owner, sdr, func.coalesce(contacts.c.n, 0))
        .outerjoin(AccountRecord, AccountRecord.id == DealRecord.company_id)
        .outerjoin(owner, owner.id == DealRecord.assigned_to_id)
        .outerjoin(sdr, sdr.id == DealRecord.sdr_id)
        .outerjoin(contacts, contacts.c.deal_id == DealRecord.id)
        .where(DealRecord.pipeline_type == "deal", DealRecord.deleted_at.is_(None))
        .order_by(DealRecord.close_date_est.asc().nulls_last(), DealRecord.created_at.desc())
    )
    if account_id:
        stmt = stmt.where(DealRecord.company_id == account_id)
    if deal_id:
        stmt = stmt.where(DealRecord.id == deal_id)
    now = utc_now_naive()
    closed = settings.closed_ids
    stage_rules = await picklists.options(session, ENTITY, "stage_rules")
    dated = picklists.with_flag(stage_rules, "shows_close_date")
    gates = readiness.build(settings, stage_rules)
    sources = {option.value for option in await picklists.options(session, ENTITY, "source")}
    cards = []
    for deal, account_name, owner_user, sdr_user, count in (await session.execute(stmt)).all():
        entered = deal.stage_entered_at or deal.created_at
        threshold = settings.stall_threshold(deal.stage)
        cards.append(Card(
            deal=deal,
            account_name=account_name,
            owner=owners.ref(owner_user, deal.assigned_to_id),
            sdr=owners.ref(sdr_user, deal.sdr_id),
            contact_count=int(count or 0),
            is_closed=deal.stage in closed,
            days_in_stage=(now - entered).days if entered else 0,
            stalled=bool(threshold is not None and entered and business_days_between(entered, now) > threshold),
            stall_threshold_days=threshold,
            shows_close_date=deal.stage in dated,
            source_choice=deal.source if deal.source in sources else UNKNOWN_SOURCE,
            flags=meddpicc.flag_matrix(deal.qualification, now=now),
            meddpicc_pending=[item.problem() for item in readiness.pending(deal.qualification, gates, deal.stage)],
        ))  # fmt: skip
    waiting = await stage_requests.waiting(session, [card.deal.id for card in cards])
    for card in cards:
        card.waiting_on_head_of_sales = card.deal.id in waiting
    return cards


async def attach_engagement(session: AsyncSession, cards: list[Card], now: datetime | None = None) -> None:
    deal_ids = [card.deal.id for card in cards]
    now = now or utc_now_naive()
    found = await engagement.board(session, deal_ids, now)
    blinking = await intent_alerts.blinking(session, deal_ids, now.date())
    notes = await stage_notes.latest_for_deals(session, deal_ids)
    authors = {note.author_id for note in notes.values() if note.author_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(authors)))).tuples().all()) if authors else {}
    for card in cards:
        card.summary, card.engagement = found[card.deal.id]
        card.blink = blinking.get(card.deal.id) if card.deal.high_intent else None
        note = notes.get(card.deal.id)
        if note is not None:
            card.latest_note = LatestStageNote(to_stage=note.to_stage, reason_category=note.reason_category, note=note.note, author=names.get(note.author_id), created_at=note.created_at, transcribing=note.transcript_status == "pending")


def to_card(card: Card) -> dict[str, Any]:
    d = card.deal
    alert = d.high_intent_payload if isinstance(d.high_intent_payload, dict) else {}
    blink = card.blink
    return {
        "id": d.id, "name": d.name, "stage": d.stage,
        "name_mismatch": needs_a_look(d.name, card.account_name, d.company_id, d.name_confirmed),
        "high_intent": bool(d.high_intent), "blinking": blink is not None,
        "high_intent_title": (blink.title if blink else alert.get("title")) if d.high_intent else None,
        "high_intent_kind": (blink.kind if blink else alert.get("kind")) if d.high_intent else None,
        "intent_score": d.intent_score, "intent_trend": d.intent_trend, "do_not_target": bool(d.do_not_target), "keep_watching": d.keep_watching, "watch_until": d.watch_until, "latest_note": card.latest_note,
        "account": AccountLink(id=d.company_id, name=card.account_name) if d.company_id and card.account_name else None,
        "value": float(d.value) if d.value is not None else None, "currency": (d.currency_code or "USD").upper(),
        "owner": card.owner, "sdr": card.sdr, "priority": d.priority_tag, "health": d.health, "health_score": d.health_score,
        "close_date_est": d.close_date_est, "close_date": d.close_date, "days_in_stage": card.days_in_stage,
        "stalled": card.stalled, "stall_threshold_days": card.stall_threshold_days,
        "next_step": d.next_step, "next_step_updated_at": d.next_step_updated_at, "next_step_due_at": d.next_step_due_at,
        "tags": card.tags, "contact_count": card.contact_count, "last_activity_at": d.last_activity_at,
        "engagement": card.engagement, "commit": card.commit,
        "meddpicc_score": meddpicc.score(d.qualification), "forecast_category": card.flags["forecast_category"],
        "meddpicc_pending": card.meddpicc_pending, "waiting_on_head_of_sales": card.waiting_on_head_of_sales,
        "source": d.source, "geography": d.geography, "region": region(d.geography),
        "is_marketing_lead": bool(d.is_marketing_lead), "marketing_source": d.marketing_source,
        "use_case": [str(item) for item in d.use_case or [] if item], "created_at": d.created_at, "updated_at": d.updated_at,
    }  # fmt: skip


def totals(cards: list[Card], weight) -> list[CurrencyTotal]:
    """Value × weight per currency (deals with no currency count as USD); the busiest currency first."""
    by_code: dict[str, CurrencyTotal] = {}
    for card in cards:
        if card.deal.value is None:
            continue
        code = (card.deal.currency_code or "USD").upper()
        entry = by_code.setdefault(code, CurrencyTotal(currency=code, total=0.0, count=0))
        entry.total += float(card.deal.value) * weight(card)
        entry.count += 1
    return sorted(by_code.values(), key=lambda entry: (-entry.count, entry.currency))


def summarize(cards: list[Card], settings: PipelineSettings, today: date, now: datetime) -> PipelineSummary:
    buckets = []
    for key in FUNNEL_KEYS:
        stages = set(settings.funnel[key])
        members = [card for card in cards if card.deal.stage in stages]
        weighted = totals(members, lambda card: settings.probabilities.get(card.deal.stage, 0.0)) if key in WEIGHTED_BUCKETS else None
        buckets.append(FunnelBucket(key=key, count=len(members), weighted=weighted))
    buckets.append(FunnelBucket(key="total", count=len(cards), weighted=None))
    open_cards = [card for card in cards if not card.is_closed]
    states = Counter(card.summary.state for card in open_cards if card.summary)
    return PipelineSummary(
        buckets=buckets,
        needs_attention=sum(1 for card in cards if needs_attention(card, now)),
        stalled=sum(1 for card in cards if card.stalled),
        overdue_close=sum(1 for card in open_cards if close_date_passed(card, today)),
        missing_close=sum(1 for card in open_cards if no_meeting_date(card)),
        committed=sum(1 for card in open_cards if card.commit),
        engagement=[EngagementCount(state=state, label=label, count=states[state]) for state, label in STATES.items()],  # type: ignore[arg-type]
    )


async def board(session: AsyncSession, filters: DealFilters, tz: str) -> DealBoard:
    settings = await load_settings(session)
    today, now = today_in(tz), utc_now_naive()
    cards = [card for card in await load_cards(session, settings, account_id=filters.account_id) if matches(card, filters, today)]
    if (partners := await partner_filters.company_ids(session, filters)) is not None:
        cards = [card for card in cards if card.deal.company_id in partners]
    await attach_engagement(session, cards, now)
    cards = [card for card in cards if matches_engagement(card, filters, now)]
    return DealBoard(items=[DealCard(**to_card(card)) for card in cards], summary=summarize(cards, settings, today, now))

