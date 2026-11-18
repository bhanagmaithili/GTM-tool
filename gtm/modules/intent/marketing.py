"""Marketing engagement as intent signals (M3, 15 Nov 2026).

Marketing tools push events (a lead form filled, an event attended, ad engagement by company, a newsletter reply, a high-intent page visit).
Each is kept once, by the sender's ``event_id``, as an ``intent_signal`` row with source "marketing". A strong one on a watched account makes it
due at the next nightly plan; the rest wait for the next check. Nothing here creates an alert or sends anything, so intent silent mode is untouched.
The whole path is behind ``marketing_signals_enabled`` (Intent settings), which ships OFF: while it is off nothing is stored.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import DateTime, String, column, select, table, text
from sqlalchemy.dialects.postgresql import UUID, insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import lifecycle
from gtm.modules.deals.models import DealRecord
from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.schedule import settings_of
from gtm.modules.intent.vocabulary import DEFAULT_STRENGTH, MARKETING_SOURCE, MARKETING_TRIGGER, STRONG_EVENT_WORDS, STRONG_PAGE_WORDS
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.watchtower.matching import trigger_watch
from gtm.platform.workspace import ALL_WORKSPACES

MarketingType = Literal["lead_form_filled", "event_attended", "ad_engagement", "newsletter_reply", "high_intent_page_visit", "post_reply"]
_ONE_PER_KEY = text("source = 'marketing'")  # written out: a bound value stops matching the partial index
_contacts = table("contacts", column("id", UUID), column("email", String))
_companies = table("companies", column("id", UUID), column("domain", String))
_accounts = table("companies", column("id", UUID), column("abm_tier", String), column("deleted_at", DateTime))


class Company(BaseModel):
    domain: str | None = Field(default=None, max_length=253, description="Needed to match a watched account; without it the event waits in triage.")
    name: str | None = Field(default=None, max_length=200)


class Person(BaseModel):
    email: str | None = Field(default=None, max_length=320)
    name: str | None = Field(default=None, max_length=200)
    linkedin_url: str | None = Field(default=None, max_length=500)


class Utm(BaseModel):
    source: str | None = Field(default=None, max_length=100)
    medium: str | None = Field(default=None, max_length=100)
    campaign: str | None = Field(default=None, max_length=200)
    content: str | None = Field(default=None, max_length=200)
    term: str | None = Field(default=None, max_length=200)


class MarketingEvent(BaseModel):
    event_id: str = Field(min_length=1, max_length=200, description="Unique per event from this sender: the idempotency key. A retry is counted once.")
    type: MarketingType
    occurred_at: datetime | None = Field(default=None, description="When it happened. Defaults to now.")
    company: Company = Field(default_factory=Company)
    person: Person | None = None
    strength: Literal["weak", "medium", "strong"] | None = Field(default=None, description="Defaults by type: form strong, event medium, ad weak, reply medium, page medium (strong for pricing, demo, contact).")
    source: str = Field(default="other", max_length=32, description="website, linkedin_ads, google_ads, email, event, webinar, other.")
    campaign: str | None = Field(default=None, max_length=200)
    asset: str | None = Field(default=None, max_length=200, description="The asset, form, page or event named.")
    url: str | None = Field(default=None, max_length=1000)
    utm: Utm | None = Field(default=None, description="Nested form, accepted for convenience. The flat utm_* fields below win when both are sent.")
    utm_source: str | None = Field(default=None, max_length=100)
    utm_medium: str | None = Field(default=None, max_length=100)
    utm_campaign: str | None = Field(default=None, max_length=200)
    utm_content: str | None = Field(default=None, max_length=200)
    utm_term: str | None = Field(default=None, max_length=200)
    landing_page_url: str | None = Field(default=None, max_length=1000, description="Same name as lead intake. Falls back to `url`.")
    detail: str | None = Field(default=None, max_length=500)
    lead_id: uuid.UUID | None = Field(default=None, description="The inbound lead this came from, if any.")
    workspace: Literal["auto", "sales", "partner"] = "auto"


class MarketingBatch(BaseModel):
    events: list[MarketingEvent] = Field(min_length=1, max_length=100)


class MarketingResult(BaseModel):
    received: int
    stored: int = 0
    duplicates: int = 0
    unmatched: int = Field(0, description="Stored, but not tied to a watched company: they wait in triage.")
    flagged: int = Field(0, description="Accounts made due for the next nightly check by a strong event.")
    failed: int = 0
    disabled: bool = Field(False, description="The switch is off: nothing was stored.")


def _utm(event: MarketingEvent) -> dict[str, str]:
    """One vocabulary with lead intake: flat utm_* names win over the nested form."""
    nested = event.utm.model_dump(exclude_none=True) if event.utm else {}
    flat = {key: getattr(event, f"utm_{key}") for key in ("source", "medium", "campaign", "content", "term")}
    return {f"utm_{key}": value for key, value in {**nested, **{k: v for k, v in flat.items() if v}}.items()}


def strength_of(event: MarketingEvent) -> str:
    if event.strength:
        return event.strength
    words = " ".join(filter(None, (event.asset, event.url, event.detail))).lower()
    if event.type == "high_intent_page_visit" and any(word in words for word in STRONG_PAGE_WORDS):
        return "strong"
    if event.type == "event_attended" and any(word in words for word in STRONG_EVENT_WORDS):
        return "strong"
    return DEFAULT_STRENGTH[event.type]


async def enabled(session: AsyncSession) -> bool:
    return bool(settings_of(await load_settings(session)).get("marketing_signals_enabled"))


async def _workspace(session: AsyncSession, event: MarketingEvent, domain: str, watch: IntentWatchRecord | None) -> str:
    """An explicit side wins. Otherwise the account's: a Partnerships sourcing account is partner, anything else sales."""
    if event.workspace != "auto":
        return event.workspace
    section = None
    if watch is not None and watch.sourcing_account_id:
        section = await session.scalar(select(SourcingAccountRecord.section).where(SourcingAccountRecord.id == watch.sourcing_account_id))
    if section is None and domain:
        section = await session.scalar(select(SourcingAccountRecord.section).where(SourcingAccountRecord.domain == domain, SourcingAccountRecord.is_test.is_(False)).limit(1).execution_options(**ALL_WORKSPACES))
    return "partner" if section == "partner" else "sales"


GATED_SIDES = ("sales",)  # C32-3: the sides whose strong signals are gated; the partner side is not (a later row)


async def _worth_follow_up(session: AsyncSession, watch: IntentWatchRecord, company_id: uuid.UUID | None) -> bool:
    """C32-3 (sales side): a strong marketing signal asks for follow-up only on a Tier 1 account (the ABM tier) or one with a deal someone is working (open stage); any other account keeps the signal on its timeline only.
    The partner side is not gated yet (a later row)."""
    if company_id is not None:
        if await session.scalar(select(_accounts.c.id).where(_accounts.c.id == company_id, _accounts.c.abm_tier == "tier_1", _accounts.c.deleted_at.is_(None))) is not None:
            return True
        if await session.scalar(select(DealRecord.id).where(DealRecord.company_id == company_id, DealRecord.deleted_at.is_(None), DealRecord.stage.not_in(lifecycle.NOT_OPEN)).limit(1).execution_options(**ALL_WORKSPACES)):
            return True
    if watch.deal_id is not None:
        stage = await session.scalar(select(DealRecord.stage).where(DealRecord.id == watch.deal_id, DealRecord.deleted_at.is_(None)).execution_options(**ALL_WORKSPACES))
        return stage is not None and stage not in lifecycle.NOT_OPEN
    return False


async def _store(session: AsyncSession, event: MarketingEvent, now: datetime, link: dict[str, Any] | None = None) -> tuple[bool, bool, bool]:
    """(stored, matched, flagged). One event, in the caller's savepoint."""
    domain = root_domain(event.company.domain)
    watch = await session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == domain)) if domain else None
    strength = strength_of(event)
    contact_id = None
    if event.person and event.person.email:
        contact_id = await session.scalar(select(_contacts.c.id).where(_contacts.c.email == event.person.email.strip().lower()).limit(1))
    link = link or {}
    contact_id = link.get("contact_id") or contact_id
    company_id = (watch.company_id if watch else None) or link.get("company_id")
    if company_id is None and domain:  # a company the CRM knows by domain, though nobody watches it: the signal still belongs on its timeline
        company_id = await session.scalar(select(_companies.c.id).where(_companies.c.domain == domain).limit(1))
    occurred = (event.occurred_at.astimezone(UTC).replace(tzinfo=None) if event.occurred_at and event.occurred_at.tzinfo else event.occurred_at) or now
    info = {
        "source": event.source, "campaign": event.campaign, "asset": event.asset, "lead_id": str(event.lead_id) if event.lead_id else None,
        "utm": _utm(event) or None, "landing_page_url": event.landing_page_url or event.url, "workspace": await _workspace(session, event, domain, watch),
    }  # fmt: skip
    values = dict(
        id=uuid.uuid4(), domain=domain or None, deal_id=watch.deal_id if watch else None, sourcing_account_id=watch.sourcing_account_id if watch else None, source=MARKETING_SOURCE,
        polarity="positive", type=event.type, detail=event.detail or event.asset or event.campaign, date=occurred.date().isoformat(), source_url=event.landing_page_url or event.url, strength=strength,
        is_trigger=False, signal_key=event.event_id, contact_id=contact_id, company_id=company_id, person=event.person.name if event.person else None,
        person_url=event.person.linkedin_url if event.person else None, company_name=(watch.company_name if watch else None) or event.company.name, captured_at=occurred,
        triage=None if watch or company_id else "unmatched", extra={"marketing": info}, created_at=now,
    )  # fmt: skip
    done = await session.execute(insert(IntentSignalRecord).values(**values).on_conflict_do_nothing(index_elements=["signal_key"], index_where=_ONE_PER_KEY))
    if not done.rowcount:
        return False, bool(watch or company_id), False
    flagged = False
    # A client is only checked when someone we know moves on; a strong form fill there is stored, never flagged.
    if watch is not None and strength == "strong" and watch.segment != "client" and not watch.trigger_reason and (info["workspace"] not in GATED_SIDES or await _worth_follow_up(session, watch, company_id)):
        trigger_watch(watch, MARKETING_TRIGGER, now)
        flagged = True
    return True, bool(watch or company_id), flagged


async def record_reply(session: AsyncSession, *, reply_id: str, domain: str | None, text: str | None, channel: str | None = None, person: Person | None = None,
                       url: str | None = None, occurred_at: datetime | None = None, now: datetime, kind: str = "post_reply") -> MarketingResult:
    """A reply someone logged on a marketing post, newsletter or follow-up becomes one signal (the reply's id keeps it once). The caller commits."""
    event = MarketingEvent(
        event_id=f"reply:{reply_id}", type="newsletter_reply" if kind == "newsletter_reply" else "post_reply", occurred_at=occurred_at, company=Company(domain=domain), person=person,
        source=channel or "other", detail=(text or "")[:500] or None, url=url,
    )  # fmt: skip
    return await ingest(session, [event], now)


async def ingest(session: AsyncSession, events: list[MarketingEvent], now: datetime, links: dict[str, dict[str, Any]] | None = None) -> MarketingResult:
    """Keep each event once. The caller commits. A failing event never fails the batch or blocks another (never lose a lead)."""
    result = MarketingResult(received=len(events))
    if not await enabled(session):
        return result.model_copy(update={"disabled": True})
    for event in events:
        try:
            async with session.begin_nested():
                stored, matched, flagged = await _store(session, event, now, (links or {}).get(event.event_id))
        except Exception:  # noqa: BLE001  one bad event must not stop the rest
            result.failed += 1
            continue
        if not stored:
            result.duplicates += 1
            continue
        result.stored += 1
        result.unmatched += 0 if matched or (links or {}).get(event.event_id, {}).get("company_id") else 1
        result.flagged += 1 if flagged else 0
    return result


def view(row: IntentSignalRecord) -> dict[str, Any]:
    info = (row.extra or {}).get("marketing") or {}
    return {
        "id": row.id, "event_id": row.signal_key, "type": row.type, "domain": row.domain, "company": row.company_name, "person": row.person, "strength": row.strength, "detail": row.detail, "date": row.date,
        "url": row.source_url, "source": info.get("source"), "campaign": info.get("campaign"), "asset": info.get("asset"), "utm": info.get("utm"), "landing_page_url": info.get("landing_page_url"), "lead_id": info.get("lead_id"), "workspace": info.get("workspace"),
        "matched": row.triage is None, "created_at": row.created_at, "acted_on_at": row.acted_on_at,
    }  # fmt: skip
