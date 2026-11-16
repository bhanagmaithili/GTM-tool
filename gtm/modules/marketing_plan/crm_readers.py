"""The "CRM record" tile kind: a Results tile that counts CRM records instead of holding a typed number.

Every reader is a plain read (SELECT count or sum), never a write. It reads only Sales and Marketing rows (the ORM reads are already scoped to the workspace; Partnerships rows
are never counted), leaves out ZZ TEST accounts, and puts no person on the tile. A reader returns (value, what it counted, as of) or None, and None shows no value: a number
that cannot be worked out (several currencies, nothing to sum) is never shown as zero. A count of nothing is a real 0.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Boolean, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.advocacy.models import ClientPermissionRecord
from gtm.modules.client_facts.models import ClientFactRecord
from gtm.modules.deals import stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.expansion.models import ExpansionPlayRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.marketing_plan import crm_event_readers
from gtm.modules.marketing_plan.models import SourceRecord, TileRecord
from gtm.platform.types import utc_now_naive

Result = tuple[Decimal, str, datetime] | None
DEFAULT_WINDOW = 30
TIER_1 = "tier_1"  # marketing_abm's stored value
NAMING_KINDS = ("logo", "case_study")  # a granted logo or case-study permission is what lets us name a customer
_meetings = table("meetings", column("company_id", UUID), column("scheduled_at"), column("status", String), column("is_internal", Boolean), column("workspace", String))
_activities = table("activities", column("contact_id", UUID), column("source", String), column("created_at"), column("metadata", JSONB))
_contacts = table("contacts", column("id", UUID), column("company_id", UUID))
_SEEN = ("sales", "marketing")  # Partnerships rows are never read here


def _real(model=AccountRecord):
    """An account that is live and is not a ZZ TEST record."""
    return (model.deleted_at.is_(None), ~func.lower(model.name).like("zz test%"))


async def _tier1(session: AsyncSession) -> list:
    return list((await session.scalars(select(AccountRecord.id).where(AccountRecord.abm_tier == TIER_1, *_real()))).all())


def _window(tile: TileRecord) -> int:
    return tile.window_days or DEFAULT_WINDOW


def _since(tile: TileRecord) -> datetime:
    return utc_now_naive() - timedelta(days=_window(tile))


async def _distinct_accounts(session: AsyncSession, column_, *where) -> int:
    live = select(AccountRecord.id).where(*_real())
    return await session.scalar(select(func.count(func.distinct(column_))).where(column_.in_(live), *where)) or 0


async def tier1_approved(session: AsyncSession, tile: TileRecord) -> Result:
    n = await session.scalar(select(func.count()).select_from(AccountRecord).where(AccountRecord.abm_tier == TIER_1, *_real())) or 0
    return Decimal(n), "CRM: accounts with the Tier 1 field set", utc_now_naive()


async def tier1_engaged(session: AsyncSession, tile: TileRecord) -> Result:
    ids, since = await _tier1(session), _since(tile)
    if not ids:
        return Decimal(0), f"CRM: Tier 1 accounts with any signal or reply, last {_window(tile)} days", utc_now_naive()
    signalled = set((await session.scalars(select(IntentSignalRecord.company_id).where(IntentSignalRecord.company_id.in_(ids), IntentSignalRecord.created_at >= since,
                                                                                         IntentSignalRecord.polarity == "positive", IntentSignalRecord.triage.is_(None)))).all())
    replied = set((await session.scalars(select(_contacts.c.company_id).select_from(_activities.join(_contacts, _contacts.c.id == _activities.c.contact_id)).where(
        _contacts.c.company_id.in_(ids), _activities.c.created_at >= since, or_(func.lower(_activities.c.source) == "email_reply", _activities.c["metadata"]["event_type"].astext == "reply_received")))).all())
    return Decimal(len(signalled | replied)), f"CRM: Tier 1 accounts with any signal or reply, last {_window(tile)} days", utc_now_naive()


async def tier1_meetings(session: AsyncSession, tile: TileRecord) -> Result:
    ids = await _tier1(session)
    n = 0
    if ids:
        n = await session.scalar(select(func.count()).select_from(_meetings).where(
            _meetings.c.company_id.in_(ids), _meetings.c.is_internal.is_(False), _meetings.c.status.in_(("scheduled", "completed")), _meetings.c.workspace.in_(_SEEN), _meetings.c.scheduled_at >= _since(tile))) or 0
    return Decimal(n), f"CRM: meetings with Tier 1 accounts, held or booked, since {_window(tile)} days ago", utc_now_naive()


async def tier1_pipeline(session: AsyncSession, tile: TileRecord) -> Result:
    ids = await _tier1(session)
    if not ids:
        return None
    closed = (await stages.load(session)).closed_ids
    rows = (await session.execute(select(DealRecord.currency_code, func.sum(DealRecord.value)).where(DealRecord.company_id.in_(ids), DealRecord.pipeline_type == "deal", DealRecord.stage.not_in(closed), DealRecord.value.is_not(None), DealRecord.deleted_at.is_(None)).group_by(DealRecord.currency_code))).all()
    if len(rows) != 1 or rows[0][1] is None:
        return None  # no open deal, or several currencies: never summed across currencies
    currency, total = rows[0]
    return Decimal(total) / 1000, f"CRM: open pipeline on Tier 1 accounts, {currency or 'USD'} thousand", utc_now_naive()


async def approved_facts_stories(session: AsyncSession, tile: TileRecord) -> Result:
    n = await _distinct_accounts(session, ClientFactRecord.account_id, ClientFactRecord.status == "approved", ClientFactRecord.kind == "number",
                                 or_(ClientFactRecord.expires_on.is_(None), ClientFactRecord.expires_on >= utc_now_naive().date()))
    return Decimal(n), "CRM: customers with at least one approved number", utc_now_naive()


async def _granted(session: AsyncSession, kinds: tuple[str, ...]) -> int:
    return await _distinct_accounts(session, ClientPermissionRecord.account_id, ClientPermissionRecord.kind.in_(kinds), ClientPermissionRecord.status == "granted",
                                    or_(ClientPermissionRecord.expires_on.is_(None), ClientPermissionRecord.expires_on >= utc_now_naive().date()))


async def client_permissions_may_name(session: AsyncSession, tile: TileRecord) -> Result:
    return Decimal(await _granted(session, NAMING_KINDS)), "CRM: customers with a granted logo or case-study permission", utc_now_naive()


async def reference_pool(session: AsyncSession, tile: TileRecord) -> Result:
    return Decimal(await _granted(session, ("reference",))), "CRM: customers with a granted reference permission", utc_now_naive()


async def expansion_opened(session: AsyncSession, tile: TileRecord) -> Result:
    n = await session.scalar(select(func.count()).select_from(ExpansionPlayRecord).where(ExpansionPlayRecord.created_at >= _since(tile), ExpansionPlayRecord.account_id.in_(select(AccountRecord.id).where(*_real())))) or 0
    return Decimal(n), f"CRM: expansion plays opened, last {_window(tile)} days", utc_now_naive()


READERS: dict[str, tuple[str, Callable[[AsyncSession, TileRecord], Awaitable[Result]]]] = {
    "tier1_approved": ("Tier 1 accounts approved (Tier 1 field set)", tier1_approved),
    "tier1_engaged": ("Tier 1 accounts engaged (any signal or reply)", tier1_engaged),
    "tier1_meetings": ("Meetings with Tier 1 accounts (held or booked)", tier1_meetings),
    "tier1_pipeline": ("Open pipeline on Tier 1 accounts (thousands, one currency)", tier1_pipeline),
    "approved_facts_stories": ("Customers with approved numbers", approved_facts_stories),
    "client_permissions_may_name": ("Customers we may name (granted logo or case study)", client_permissions_may_name),
    "reference_pool": ("Reference customers (granted reference permission)", reference_pool),
    "expansion_opened": ("Expansion plays opened", expansion_opened),
}
from gtm.modules.marketing_plan import crm_lead_readers, crm_more_readers  # noqa: E402  (it reads this module's helpers, so it is imported after them)

READERS.update(crm_more_readers.READERS)
crm_event_readers.EVENT_READERS.update(crm_more_readers.EVENT_READERS)
LABELS = {**{k: v[0] for k, v in READERS.items()}, **{k: v[0] for k, v in crm_event_readers.EVENT_READERS.items()}, **{k: v[0] for k, v in crm_lead_readers.SOURCE_READERS.items()}}


def valid(ref: str | None) -> bool:
    """A known reader; an event reader also needs its event id (reader:<id>)."""
    name, arg = crm_event_readers.split(ref)
    return (name in READERS and ":" not in (ref or "")) or ((name in crm_event_readers.EVENT_READERS or name in crm_lead_readers.SOURCE_READERS) and arg is not None)


async def read(session: AsyncSession, tile: TileRecord) -> Result:
    name, event_id = crm_event_readers.split(tile.source_ref)
    if name in crm_event_readers.EVENT_READERS:
        event = await crm_event_readers.event_of(session, event_id) if event_id else None
        return await crm_event_readers.EVENT_READERS[name][1](session, tile, event) if event else None
    if name in crm_lead_readers.SOURCE_READERS:
        source = await session.get(SourceRecord, event_id) if event_id else None
        return await crm_lead_readers.SOURCE_READERS[name][1](session, tile, source) if source else None
    reader = READERS.get(tile.source_ref or "")
    return await reader[1](session, tile) if reader else None
