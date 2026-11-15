"""What Studio is told about each account in a check (spec 8.5 and 15.6)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stage_notes
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.outreach import pause_notes
from gtm.modules.deals.models import DealRecord
from gtm.modules.events.brief import for_companies as events_for_companies
from gtm.modules.intent.models import IntentScoreRecord, IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.people import key_people
from gtm.modules.intent.schedule import settings_of
from gtm.modules.intent.vocabulary import MARKETING_NOTES, MQL_STAGE, PARTNER_SLOT, PREVIOUS_SIGNALS, SIGNALS_PER_ITEM
from gtm.modules.sourcing import past_context
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.identity import UserRecord

_recotap = table("recotap_accounts", column("company_id", UUID), column("score"), column("journey_stage", String), column("crm_journey_stage", String))
_EXTERNAL_SOURCES = ("crm_engagement", "recotap", "salesnav", "signado", "events", "job_board", "news_feed", "migration", "marketing")


def _uploaded_signals(account_signals: Any) -> list[str]:
    """Strings like "+ label: value" from the account's stored research."""
    uploaded = (account_signals or {}).get("uploaded_signals") if isinstance(account_signals, dict) else None
    if not isinstance(uploaded, dict):
        return []
    lines = []
    for mark, key in (("+", "positive"), ("-", "negative")):
        for item in uploaded.get(key) or []:
            if isinstance(item, dict) and item.get("value"):
                lines.append(f"{mark} {item.get('label') or item.get('key') or 'signal'}: {item['value']}")
    return lines


def _marketing_fields(signal: IntentSignalRecord) -> dict[str, Any]:
    """Extra keys only marketing signals carry (contract: marketing_engagement). Other sources add nothing, so today's agents see no change."""
    if signal.source != "marketing":
        return {}
    info = (signal.extra or {}).get("marketing") or {}
    return {"strength": signal.strength, "campaign": info.get("campaign"), "asset": info.get("asset"), "workspace": info.get("workspace")}


def _with_notes(context: dict[str, Any] | None, lines: list[str]) -> dict[str, Any] | None:
    return context if not lines else {**(context or {}), "notes": [*((context or {}).get("notes") or []), *lines]}


def marketing_notes(signals: list[IntentSignalRecord], since: datetime | None) -> list[str]:
    """Marketing engagement as plain lines for a workflow that doesn't read external_signals (the partner one reads past_context.notes). Newest first."""
    lines = []
    for signal in signals:
        if signal.source != "marketing" or (since is not None and signal.created_at <= since):
            continue
        info = (signal.extra or {}).get("marketing") or {}
        what = (signal.type or "engagement").replace("_", " ")
        named = " ".join(part for part in (f"'{info['asset']}'" if info.get("asset") else "", f"(campaign {info['campaign']})" if info.get("campaign") else "") if part)
        lines.append(f"Marketing: {what} {named}, {signal.strength or 'medium'}, {signal.date or ''}".replace(" ,", ",").strip(", "))
    return lines[:MARKETING_NOTES]


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    request = run.request or {}
    ids = [uuid.UUID(value) for value in request.get("watch_ids", [])]
    rows = list((await session.scalars(select(IntentWatchRecord).where(IntentWatchRecord.id.in_(ids)).order_by(IntentWatchRecord.domain))).all())
    deal_ids = {row.deal_id for row in rows if row.deal_id}
    company_ids = {row.company_id for row in rows if row.company_id}
    domains = [row.domain for row in rows]
    deals = {deal.id: deal for deal in (await session.scalars(select(DealRecord).where(DealRecord.id.in_(deal_ids)))).all()} if deal_ids else {}
    owner_ids = {person for deal in deals.values() for person in (deal.assigned_to_id, deal.sdr_id) if person}
    owners = {user.id: user for user in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(owner_ids)))).all()} if owner_ids else {}
    accounts = dict((await session.execute(select(AccountRecord.id, AccountRecord.intent_signals).where(AccountRecord.id.in_(company_ids)))).tuples().all()) if company_ids else {}
    recotap = {found.company_id: found for found in (await session.execute(
        select(_recotap.c.company_id, func.max(_recotap.c.score).label("score"), func.max(func.coalesce(_recotap.c.crm_journey_stage, _recotap.c.journey_stage)).label("stage")).where(_recotap.c.company_id.in_(company_ids)).group_by(_recotap.c.company_id)
    )).all()} if company_ids else {}  # fmt: skip
    signals = list((await session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.domain.in_(domains), IntentSignalRecord.triage.is_(None)).order_by(IntentSignalRecord.created_at.desc()))).all())
    latest_score = {}
    for score in (await session.scalars(select(IntentScoreRecord).where(IntentScoreRecord.domain.in_(domains)).order_by(IntentScoreRecord.created_at))).all():
        latest_score[score.domain] = score.score
    people = await key_people(session, company_ids) if company_ids else {}
    contexts = await past_context.build(session, company_ids)
    events = await events_for_companies(session, company_ids) if company_ids else {}
    notes = await stage_notes.for_agents(session, company_ids)
    rep_notes = await pause_notes.rep_notes(session, company_ids)

    notes_on = run.job_slot == PARTNER_SLOT and bool(settings_of(await load_settings(session)).get("marketing_signals_enabled"))
    items = []
    for row in rows:
        deal = deals.get(row.deal_id) if row.deal_id else None
        ae, sdr = owners.get(deal.assigned_to_id) if deal and deal.assigned_to_id else None, owners.get(deal.sdr_id) if deal and deal.sdr_id else None
        own = [signal for signal in signals if signal.domain == row.domain]
        checked_found = [signal for signal in own if signal.source == "intent_agent"]
        previous = (_uploaded_signals(accounts.get(row.company_id)) + [f"{'+' if signal.polarity == 'positive' else '-'} {signal.type or 'signal'}: {signal.detail}" for signal in checked_found if signal.detail])[:PREVIOUS_SIGNALS]
        external = [
            {"source": signal.source, "type": signal.type, "person": signal.person, "title": signal.title, "detail": signal.detail, "date": signal.date, "url": signal.source_url, **_marketing_fields(signal)}
            for signal in own
            if signal.source in _EXTERNAL_SOURCES and (row.last_checked_at is None or signal.created_at > row.last_checked_at)
        ][:SIGNALS_PER_ITEM]
        seen = recotap.get(row.company_id)
        items.append({
            "domain": row.domain, "company": row.company_name, "watch_reason": row.trigger_reason or f"{row.segment}_schedule", "segment": row.segment,
            "deal_id": str(row.deal_id) if row.deal_id else None, "deal_stage": deal.stage if deal else row.stage,
            "motion_fit": deal.motion_fit if deal and deal.stage == MQL_STAGE else None,
            "owner": {"ae": ae.name if ae else None, "sdr": sdr.name if sdr else None, "ae_active": bool(ae and ae.is_active), "sdr_active": bool(sdr and sdr.is_active)},
            "last_checked_at": f"{row.last_checked_at.isoformat()}Z" if row.last_checked_at else None,
            "previous_intent_score": latest_score.get(row.domain, row.last_score), "previous_signals": previous, "past_context": _with_notes(contexts.get(row.company_id), marketing_notes(own, row.last_checked_at) if notes_on else []),
            "recotap": {"stage": seen.stage, "score": seen.score} if seen else None, "contacts": [person.for_studio() for person in people.get(row.company_id, [])], "external_signals": external, "events": events.get(row.company_id, []),
            "stage_notes": notes.get(row.company_id, []),
            "rep_notes": rep_notes.get(row.company_id, []),
        })  # fmt: skip
    settings = settings_of(await load_settings(session))
    # Nested objects go as a JSON string, because Studio templates read top-level values.
    silent = (await notification_settings.load(session)).intent_silent_mode
    return {"mode": request.get("mode", "scan"), "batch_size": settings["batch_size"], "data": json.dumps({"items": items, "silent": silent}, default=str)}
