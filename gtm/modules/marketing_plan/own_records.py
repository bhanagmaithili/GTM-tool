"""The honest result for a channel whose tool is the CRM itself: a count the CRM already keeps, chosen by rule, with the label shown.

Two kinds of rule, both read only and bounded to a handful of grouped counts per page read:
- a channel that matches an existing Results-tile reader (Tier 1 accounts, signals, permissions, numbers signed off, stories, reviews, reference calls, expansion) uses that reader as it is;
- an Events channel counts events of its type (trade show, roundtable, webinar), the accounts on their lists, the leads captured at them, the people started from an event in a sequence and the follow-ups started.
A channel no rule names has no number in the CRM: only a person can measure it, and the grid says so. A reader that fails or finds nothing is left out, never shown as zero.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import crm_event_readers, crm_readers
from gtm.modules.marketing_plan.models import TileRecord
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)
Line = tuple[str, Decimal, str]  # (label, value, what it counted)

# channel name (loose, starts with) -> the existing readers whose counts are this channel's own results
READER_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("hunt list", ("tier1_approved", "tier1_engaged")),
    ("one to one outreach", ("tier1_engaged", "tier1_meetings")),
    ("account signals", ("signals_acted_on", "signals_to_meetings")),
    ("client roster", ("clients_with_permission",)),
    ("approved numbers", ("numbers_signed_off",)),
    ("case studies", ("stories_live",)),
    ("review program", ("reviews_published",)),
    ("reference program", ("reference_calls_given", "reference_pool")),
    ("expansion plays", ("expansion_opened", "expansion_pipeline")),
)
# channel name (loose, starts with) -> (the event types it is about, which counts)
EVENT_RULES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("tradeshows", ("tradeshow",), ("events", "accounts")),
    ("roundtables and dinners", ("roundtable",), ("events", "accounts")),
    ("roundtable dinners", ("roundtable",), ("events", "accounts")),
    ("webinars", ("webinar",), ("events", "accounts")),
    ("event invites", ("tradeshow", "roundtable", "webinar"), ("accounts",)),
    ("booth capture", ("tradeshow",), ("leads",)),
    ("pre event outreach", ("tradeshow", "roundtable", "webinar"), ("started", "replied")),
    ("post event follow up", ("tradeshow", "roundtable", "webinar"), ("followups",)),
)
SHARE_CHANNELS = ("employee share kit",)
_SEEN = crm_event_readers._SEEN  # noqa: SLF001
_events = table("events", column("id", UUID), column("type", String), column("workspace", String))
_accounts = table("event_accounts", column("event_id", UUID), column("account_id", UUID), column("attending", Boolean), column("workspace", String))
_leads = table("event_lead_details", column("event_id", UUID), column("workspace", String))
_enrollments = table("enrollments", column("event_id", UUID), column("replied_at"))
_kit_items = table("share_kit_items", column("status", String))
_kit_clicks = table("share_kit_clicks", column("kind", String), column("created_at"))
_followups = table("event_followup_sequences", column("event_id", UUID), column("people_enrolled"))


async def _events_count(session: AsyncSession, types: tuple[str, ...]) -> Line:
    n = await session.scalar(select(func.count()).select_from(_events).where(_events.c.type.in_(types), _events.c.workspace.in_(_SEEN))) or 0
    return "events", Decimal(n), f"Events module: {n} {'/'.join(types)} events (Partnerships events are not counted)"


async def _accounts_count(session: AsyncSession, types: tuple[str, ...]) -> Line:
    n = await session.scalar(select(func.count()).select_from(_accounts.join(_events, _events.c.id == _accounts.c.event_id)).where(
        _events.c.type.in_(types), _events.c.workspace.in_(_SEEN), _accounts.c.workspace.in_(_SEEN), _accounts.c.attending.is_(True),
        or_(_accounts.c.account_id.is_(None), _accounts.c.account_id.in_(crm_event_readers._real_accounts())))) or 0  # noqa: SLF001
    return "accounts on event lists", Decimal(n), f"Events module: accounts on the lists of {'/'.join(types)} events"


async def _leads_count(session: AsyncSession, types: tuple[str, ...]) -> Line:
    n = await session.scalar(select(func.count()).select_from(_leads.join(_events, _events.c.id == _leads.c.event_id)).where(_events.c.type.in_(types), _events.c.workspace.in_(_SEEN))) or 0
    return "leads captured at events", Decimal(n), f"Events module: leads captured at {'/'.join(types)} events"


async def _started(session: AsyncSession, types: tuple[str, ...]) -> Line:
    n = await session.scalar(select(func.count()).select_from(_enrollments.join(_events, _events.c.id == _enrollments.c.event_id)).where(_events.c.type.in_(types), _events.c.workspace.in_(_SEEN))) or 0
    return "people started in a sequence from an event", Decimal(n), "Sequences: people started from an event's page"


async def _replied(session: AsyncSession, types: tuple[str, ...]) -> Line:
    n = await session.scalar(select(func.count()).select_from(_enrollments.join(_events, _events.c.id == _enrollments.c.event_id)).where(
        _events.c.type.in_(types), _events.c.workspace.in_(_SEEN), _enrollments.c.replied_at.is_not(None))) or 0
    return "replies from them", Decimal(n), "Sequences: replies from people started from an event"


async def _followups_count(session: AsyncSession, types: tuple[str, ...]) -> Line:
    n = await session.scalar(select(func.coalesce(func.sum(_followups.c.people_enrolled), 0)).select_from(_followups.join(_events, _events.c.id == _followups.c.event_id)).where(
        _events.c.type.in_(types), _events.c.workspace.in_(_SEEN))) or 0
    return "people enrolled in post-event follow-ups", Decimal(n), "Events module: people enrolled in follow-up sequences"


async def _share_kit(session: AsyncSession) -> list[Line]:
    from datetime import timedelta

    since = utc_now_naive() - timedelta(days=30)
    live = await session.scalar(select(func.count()).select_from(_kit_items).where(_kit_items.c.status == "live")) or 0
    shared = await session.scalar(select(func.count()).select_from(_kit_clicks).where(_kit_clicks.c.kind == "shared", _kit_clicks.c.created_at >= since)) or 0
    return [("posts live in the share kit", Decimal(live), "Share kit: live items"), ("shares by staff, last 30 days", Decimal(shared), "Share kit: clicks marked shared in the last 30 days")]


_EVENT_COUNTS: dict[str, Callable[[AsyncSession, tuple[str, ...]], Awaitable[Line]]] = {
    "events": _events_count, "accounts": _accounts_count, "leads": _leads_count, "started": _started, "replied": _replied, "followups": _followups_count,
}


async def lines_for(session: AsyncSession, channel_key: str, cache: dict) -> list[Line]:
    """The CRM's own counts for a channel (its loose name key), or [] when no rule names it. ``cache`` shares one reader result between channels."""
    out: list[Line] = []
    for prefix, readers in READER_RULES:
        if channel_key.startswith(prefix):
            for rid in readers:
                if rid not in cache:
                    try:
                        async with session.begin_nested():  # a failed statement aborts a Postgres transaction: the savepoint keeps the rest of the page read alive
                            found = await crm_readers.read(session, TileRecord(source_kind="crm_record", source_ref=rid, window_days=30))
                    except Exception:  # a reader that fails is left out, logged, never a zero
                        log.exception("own-records reader failed: %s", rid)
                        found = None
                    cache[rid] = (crm_readers.READERS[rid][0], found)
                label, found = cache[rid]
                if found:
                    out.append((label, found[0], found[1]))
    if any(channel_key.startswith(p) for p in SHARE_CHANNELS):
        if "share" not in cache:
            try:
                async with session.begin_nested():
                    cache["share"] = await _share_kit(session)
            except Exception:
                log.exception("own-records share kit read failed")
                cache["share"] = []
        out += cache["share"]
    for prefix, types, counts in EVENT_RULES:
        if channel_key.startswith(prefix):
            for which in counts:
                key = (which, types)
                if key not in cache:
                    try:
                        async with session.begin_nested():
                            cache[key] = await _EVENT_COUNTS[which](session, types)
                    except Exception:
                        log.exception("own-records event count failed: %s", which)
                        cache[key] = None
                if cache[key]:
                    out.append(cache[key])
    return out


def as_of() -> datetime:
    return utc_now_naive()
