"""Send to platforms: build the conversion events, review them, send them. An event is built from a stage a person reached (MQL from the lead score; SQL, Opportunity and Closed won from the account's deals) and goes to the ad platform the person's first touch came from,
once per person per stage per platform. Building changes nothing outside this table and sends nothing. A row is sent only when a person clicks Send, and a sent row is never sent twice.

Nothing here talks to an ad platform by itself: a platform is connected when a sender is registered for it in ``SENDERS``. With no sender, Send fails each row with "Platform not connected" and keeps it, so nothing is lost and nothing pretends to be sent."""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.lead_scoring.models import LeadScoreRecord as Score
from gtm.modules.platform_sends.models import PlatformEventRecord as Event
from gtm.modules.platform_sends import mapping
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable

PLATFORMS = {"google_ads": "Google Ads", "linkedin": "LinkedIn Ads", "reddit": "Reddit Ads", "meta": "Meta Ads", "openai": "OpenAI Ads"}
CHANNEL_TO_PLATFORM = {label: key for key, label in PLATFORMS.items()}
CLICK_IDS = {"google_ads": ("gclid", "gbraid", "wbraid"), "linkedin": ("li_fat_id",), "reddit": ("rdt_cid",), "meta": ("fbc", "fbclid"), "openai": ()}
STAGES = {"mql": "MQL", "sql": "SQL", "opportunity": "Opportunity", "closed_won": "Closed won"}
# The values, the deal stages that make each event and the upload windows are the Event mapping (mapping.py): the Demand gen flow's own until a marketing admin changes them.
FIXED, DEAL_STAGE, WINDOW_DAYS = mapping.DEFAULT_VALUES, mapping.DEFAULT_DEAL_STAGE, mapping.DEFAULT_WINDOWS
OPEN = ("pending", "failed")

Sender = Callable[[list[Event]], Awaitable[dict[uuid.UUID, tuple[bool, str | None]]]]
SENDERS: dict[str, Sender] = {}  # platform -> the function that really sends a batch; none is registered until a platform is connected


async def as_sales(session: AsyncSession, work: Callable[[], Awaitable[Any]]) -> Any:
    """Deals are Sales data, and a Marketing request sees none of them: read them as the Sales workspace, read only, then go back (the way Expansion reads customers)."""
    before = workspace.current(session)
    workspace.scope(session, workspace.SALES)
    try:
        return await work()
    finally:
        workspace.scope(session, before)


def hashed(email: str | None) -> str | None:
    cleaned = (email or "").strip().lower()
    return hashlib.sha256(cleaned.encode()).hexdigest() if cleaned else None


def identifier_for(platform: str, lead: Lead) -> tuple[str | None, str | None]:
    """(kind, value): the platform's own click ID when the person arrived with one, else the hashed work email, else nothing."""
    a = lead.attribution or {}
    for key in CLICK_IDS[platform]:
        if a.get(key):
            return "click_id", str(a[key])[:200]
    hash_ = hashed(lead.email)
    return ("email_hash", hash_) if hash_ else (None, None)


def mask(value: str | None) -> str:
    return "" if not value else (value if len(value) <= 10 else f"{value[:6]}…{value[-4:]}")


def platform_of(lead: Lead) -> str | None:
    a = lead.attribution or {}
    return CHANNEL_TO_PLATFORM.get(a.get("touch_channel") or "") if a.get("touch_group") == "Paid" else None


def _expired(platform: str, event_time: datetime, now: datetime, windows: dict[str, int]) -> bool:
    return now - event_time > timedelta(days=windows[platform])


async def _stage_times(session: AsyncSession, lead: Lead, score: Score | None, mapped: mapping.Mapping) -> dict[str, tuple[datetime, Decimal]]:
    """{stage: (when, value)} this person has reached. MQL is the first time the person was Ready for SDR or Hot (or pushed), never one the engine undid; the deal stages are the account's."""
    out: dict[str, tuple[datetime, Decimal]] = {}
    if score is not None and score.band != "disqualified" and (score.ready_at is not None or score.pushed_at is not None):
        out["mql"] = (min(t for t in (score.ready_at, score.pushed_at) if t is not None), mapped.values["mql"])
    if lead.account_id is not None:
        query = (select(StageHistoryRecord.to_stage, StageHistoryRecord.changed_at, DealRecord.value).join(DealRecord, DealRecord.id == StageHistoryRecord.deal_id)
                 .where(DealRecord.company_id == lead.account_id, StageHistoryRecord.to_stage.in_(tuple(mapped.deal_stage))).order_by(StageHistoryRecord.changed_at))
        rows = await as_sales(session, lambda: session.execute(query))
        rows = rows.all()
        for to_stage, when, value in rows:
            stage = mapped.deal_stage[to_stage]
            if stage not in out:
                out[stage] = (when.replace(tzinfo=None) if when.tzinfo else when, mapped.values.get(stage, Decimal(value or 0)))
    return out


async def build(session: AsyncSession, now: datetime) -> int:
    """Make a row for every stage a paid-channel person has reached that has none yet. Safe to run again: a person, stage and platform is built once. Returns how many rows were added."""
    leads = list((await session.scalars(select(Lead).where(Lead.is_test.is_(False), Lead.attribution["touch_group"].astext == "Paid"))).all())
    if not leads:
        return 0
    mapped = await mapping.load(session)
    scores = {s.lead_id: s for s in (await session.scalars(select(Score).where(Score.lead_id.in_([l.id for l in leads])))).all()}
    have = {(r.lead_id, r.platform, r.stage) for r in (await session.execute(select(Event.lead_id, Event.platform, Event.stage))).all()}
    first_in_account: dict[uuid.UUID, uuid.UUID] = {}
    for lead in sorted(leads, key=lambda l: l.received_at.replace(tzinfo=None)):
        if lead.account_id is not None:
            first_in_account.setdefault(lead.account_id, lead.id)  # the deal's stages are sent for the account's first paid person, never for each of them
    added = 0
    for lead in leads:
        platform = platform_of(lead)
        if platform is None:
            continue
        reached = await _stage_times(session, lead, scores.get(lead.id), mapped)
        if lead.account_id is not None and first_in_account.get(lead.account_id) != lead.id:
            reached = {k: v for k, v in reached.items() if k == "mql"}
        for stage, (when, value) in reached.items():
            if (lead.id, platform, stage) in have:
                continue
            kind, ident = identifier_for(platform, lead)
            skip = "no identifier to match the person with" if kind is None else "expired: older than the platform accepts" if _expired(platform, when, now, mapped.windows) else None
            session.add(Event(id=uuid.uuid4(), lead_id=lead.id, platform=platform, stage=stage, event_time=when, value=value, identifier_kind=kind, identifier=ident, status="skipped" if skip else "pending", reason=skip, batch_date=now.date()))
            added += 1
    await session.flush()
    return added


async def hold(session: AsyncSession, row_id: uuid.UUID, held: bool) -> Event:
    row = await session.get(Event, row_id, with_for_update=True)
    if row is None:
        raise NotFound("That event doesn't exist.")
    if row.status not in ("pending", "held", "failed"):
        raise Conflict("A sent or skipped event can't be held back.")
    row.status = "held" if held else "pending"
    await session.flush()
    return row


async def send(session: AsyncSession, actor: Actor, platform: str, now: datetime) -> dict[str, Any]:
    """Send every pending and failed row of one platform that is not held back. The same row is never sent twice."""
    if platform not in PLATFORMS:
        raise Unprocessable("That is not one of the ad platforms.")
    rows = list((await session.scalars(select(Event).where(Event.platform == platform, Event.status.in_(OPEN)).order_by(Event.event_time).with_for_update())).all())
    windows = (await mapping.load(session)).windows
    sender = SENDERS.get(platform)
    sent = failed = skipped = 0
    results: dict[uuid.UUID, tuple[bool, str | None]] = {}
    live = []
    for row in rows:
        if _expired(platform, row.event_time, now, windows):
            row.status, row.reason = "skipped", "expired: older than the platform accepts"
            skipped += 1
        else:
            live.append(row)
    if live and sender is not None:
        results = await sender(live)
    for row in live:
        row.attempts += 1
        ok, why = results.get(row.id, (False, "Platform not connected" if sender is None else "The platform gave no answer for this event."))
        if ok:
            row.status, row.reason, row.sent_by_id, row.sent_at = "sent", None, actor.user_id, now
            sent += 1
        else:
            row.status, row.reason = "failed", why
            failed += 1
    await session.flush()
    from gtm.modules import demand_nudges

    await demand_nudges.events_failed(session, platform, failed, now)
    return {"platform": platform, "sent": sent, "failed": failed, "skipped": skipped, "connected": sender is not None}


async def counts(session: AsyncSession) -> dict[str, dict[str, int]]:
    out = {p: {"pending": 0, "held": 0, "sent": 0, "failed": 0, "skipped": 0} for p in PLATFORMS}
    for platform, status in (await session.execute(select(Event.platform, Event.status))).all():
        if platform in out:
            out[platform][status] = out[platform].get(status, 0) + 1
    return out
