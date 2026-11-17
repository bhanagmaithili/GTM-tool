"""More CRM record readers for the tiles the 52-channel fix list names: signals acted on and that led to meetings, permissions, approved numbers, live stories, published
reviews, reference calls, expansion pipeline and champions on an event list. Read-only; ZZ TEST and deleted accounts are left out; no value when it cannot be worked out.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Boolean, String, column, exists, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.advocacy.models import AdvocacyAskRecord
from gtm.modules.client_facts.models import ClientFactRecord
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.deals import stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.directories import referrals as directory_referrals
from gtm.modules.expansion.models import ExpansionPlayRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan import crm_common as base
from gtm.modules.marketing_plan.models import TileRecord
from gtm.platform.types import utc_now_naive

Result = tuple[Decimal, str, datetime] | None
ACT_HOURS, MEETING_DAYS = 48, 30  # a signal is acted on if a person marked it acted within 2 days; it led to a meeting if one was booked or held within 30 days
_activities = table("activities", column("contact_id", UUID), column("source", String), column("created_at"), column("created_by_id", UUID))
_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("buying_role", String))
_meetings = table("meetings", column("company_id", UUID), column("scheduled_at"), column("status", String), column("is_internal", Boolean), column("workspace", String))
_event_accounts = table("event_accounts", column("event_id", UUID), column("account_id", UUID), column("attending", Boolean), column("workspace", String))


def _live():
    return select(AccountRecord.id).where(*base._real())


def _live_signals(tile: TileRecord, ids: list):
    """Positive signals on Tier 1 accounts in the window that are matched (not waiting in triage): a layoff or a dismissed signal is not engagement."""
    return (IntentSignalRecord.company_id.in_(ids), IntentSignalRecord.created_at >= base._since(tile), IntentSignalRecord.polarity == "positive", IntentSignalRecord.triage.is_(None))


async def signals_acted_on(session: AsyncSession, tile: TileRecord) -> Result:
    ids = await base._tier1(session)
    n = 0
    if ids:
        acted = (IntentSignalRecord.acted_on_at.is_not(None)) & (IntentSignalRecord.acted_on_at <= IntentSignalRecord.created_at + timedelta(hours=ACT_HOURS))  # what the Acted button writes
        n = await session.scalar(select(func.count()).select_from(IntentSignalRecord).where(*_live_signals(tile, ids), acted)) or 0
    return Decimal(n), f"CRM: Tier 1 signals, last {base._window(tile)} days, a person marked acted within {ACT_HOURS // 24} days", utc_now_naive()


async def signals_to_meetings(session: AsyncSession, tile: TileRecord) -> Result:
    ids = await base._tier1(session)
    n = 0
    if ids:
        met = exists().where(_meetings.c.company_id == IntentSignalRecord.company_id, _meetings.c.is_internal.is_(False), _meetings.c.status.in_(("scheduled", "completed")),
                             _meetings.c.workspace.in_(base._SEEN), _meetings.c.scheduled_at >= IntentSignalRecord.created_at, _meetings.c.scheduled_at <= IntentSignalRecord.created_at + timedelta(days=MEETING_DAYS))
        n = await session.scalar(select(func.count()).select_from(IntentSignalRecord).where(*_live_signals(tile, ids), met)) or 0
    return Decimal(n), f"CRM: Tier 1 signals, last {base._window(tile)} days, followed by a meeting within {MEETING_DAYS} days", utc_now_naive()


async def clients_with_permission(session: AsyncSession, tile: TileRecord) -> Result:
    return Decimal(await base._granted(session, ("quote", "logo", "case_study", "reference", "other"))), "CRM: customers with any granted, unexpired permission", utc_now_naive()


async def numbers_signed_off(session: AsyncSession, tile: TileRecord) -> Result:
    n = await session.scalar(select(func.count()).select_from(ClientFactRecord).where(ClientFactRecord.status == "approved", ClientFactRecord.kind == "number", ClientFactRecord.account_id.in_(_live()),
                                                                                       or_(ClientFactRecord.expires_on.is_(None), ClientFactRecord.expires_on >= utc_now_naive().date()))) or 0
    return Decimal(n), "CRM: approved, unexpired customer numbers", utc_now_naive()


async def stories_live(session: AsyncSession, tile: TileRecord) -> Result:
    """Case studies posted with a link. How many of them a deal names is said in the reason: a deal carries the marketing asset it came from in marketing_attribution (asset_id, or the asset key)."""
    posted = ContentPieceRecord.kind == "case_study", ContentPieceRecord.posted_url.is_not(None)
    n = await session.scalar(select(func.count()).select_from(ContentPieceRecord).where(*posted)) or 0
    on_deal = exists().where(DealRecord.deleted_at.is_(None), or_(DealRecord.marketing_attribution["asset_id"].astext == func.cast(AssetRecord.id, String),
                                                                   func.lower(DealRecord.marketing_attribution["asset"].astext) == func.lower(AssetRecord.asset_key)))
    used = await session.scalar(select(func.count(func.distinct(ContentPieceRecord.id))).select_from(ContentPieceRecord).join(AssetRecord, AssetRecord.id == ContentPieceRecord.asset_id).where(*posted, on_deal)) or 0
    return Decimal(n), f"CRM: case studies marked as posted with their link; {used} of {n} named as the source asset of at least one deal", utc_now_naive()


async def _asks_done(session: AsyncSession, tile: TileRecord, kind: str) -> int:
    return await session.scalar(select(func.count()).select_from(AdvocacyAskRecord).where(AdvocacyAskRecord.kind == kind, AdvocacyAskRecord.status == "done", AdvocacyAskRecord.account_id.in_(_live()),
                                                                                         AdvocacyAskRecord.outcome_on >= base._since(tile).date())) or 0


async def reviews_published(session: AsyncSession, tile: TileRecord) -> Result:
    return Decimal(await _asks_done(session, tile, "review")), f"CRM: review asks that ended done, last {base._window(tile)} days", utc_now_naive()


async def reference_calls_given(session: AsyncSession, tile: TileRecord) -> Result:
    return Decimal(await _asks_done(session, tile, "reference")), f"CRM: reference asks that ended done, last {base._window(tile)} days", utc_now_naive()


async def expansion_pipeline(session: AsyncSession, tile: TileRecord) -> Result:
    accepted = select(ExpansionPlayRecord.account_id).where(ExpansionPlayRecord.status == "accepted", ExpansionPlayRecord.account_id.in_(_live()))
    closed = (await stages.load(session)).closed_ids
    rows = (await session.execute(select(DealRecord.currency_code, func.sum(DealRecord.value)).where(DealRecord.company_id.in_(accepted), DealRecord.pipeline_type == "deal", DealRecord.stage.not_in(closed), DealRecord.value.is_not(None),
                                                                                                    DealRecord.deleted_at.is_(None)).group_by(DealRecord.currency_code))).all()
    if len(rows) != 1 or rows[0][1] is None:
        return None
    return Decimal(rows[0][1]) / 1000, f"CRM: open pipeline on accounts with an accepted expansion play, {rows[0][0] or 'USD'} thousand", utc_now_naive()


async def event_champions(session: AsyncSession, tile: TileRecord, event) -> Result:
    champion = exists().where(_contacts.c.company_id == _event_accounts.c.account_id, _contacts.c.buying_role == "champion")
    n = await session.scalar(select(func.count(func.distinct(_event_accounts.c.account_id))).where(_event_accounts.c.event_id == event.id, _event_accounts.c.workspace.in_(base._SEEN),
                                                                                                   _event_accounts.c.attending.is_(True), champion, _event_accounts.c.account_id.in_(_live()))) or 0
    return Decimal(n), f"CRM: accounts on the {event.name} list with a champion contact", utc_now_naive()


async def referrals_by_listing(session: AsyncSession, tile: TileRecord) -> Result:
    """Leads that came in through a directory listing's tracked link (utm_source directory) in the window, over all active listings; the per-listing split is on the Directories page."""
    days = base._window(tile)
    got = await directory_referrals.read(session, days)
    total = got.total_leads + got.other_leads
    if not got.items and not total:
        return None  # no listing yet and no directory lead: nothing to count
    return Decimal(total), f"CRM: leads through directory listings' tracked links, last {days} days, across {len(got.items)} listings ({got.other_leads} on a link not matched to a listing)", utc_now_naive()


READERS = {
    "signals_acted_on": ("Tier 1 signals acted on within 2 days", signals_acted_on),
    "signals_to_meetings": ("Tier 1 signals that led to a meeting", signals_to_meetings),
    "clients_with_permission": ("Customers with a recorded permission (any kind)", clients_with_permission),
    "numbers_signed_off": ("Customer numbers signed off (approved facts)", numbers_signed_off),
    "stories_live": ("Case studies live (posted with a link)", stories_live),
    "reviews_published": ("Reviews published (review asks done)", reviews_published),
    "reference_calls_given": ("Reference calls given (reference asks done)", reference_calls_given),
    "referrals_by_listing": ("Leads through directory listings (tracked links)", referrals_by_listing),
    "expansion_pipeline": ("Expansion pipeline (open deals on accounts with an accepted play)", expansion_pipeline),
}
EVENT_READERS = {"event_champions": ("One event: accounts with a champion contact", event_champions)}
