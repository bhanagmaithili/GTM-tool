"""What Studio is told about each account in a check (spec 8.5 and 15.6)."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.intent.models import IntentScoreRecord, IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.schedule import settings_of
from gtm.modules.intent.vocabulary import KEY_PEOPLE, MQL_STAGE, PREVIOUS_SIGNALS, SIGNALS_PER_ITEM
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing import past_context
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.identity import UserRecord

_SENIOR = re.compile(r"\b(vp|svp|evp|vice president|head|director|chief)\b", re.IGNORECASE)
_RELEVANT = re.compile(r"professional services|implementation|delivery|onboarding|customer success|services|operations", re.IGNORECASE)
_activities = table("activities", column("contact_id", UUID), column("source", String), column("type", String), column("metadata", JSONB))
_recotap = table("recotap_accounts", column("company_id", UUID), column("score"), column("journey_stage", String), column("crm_journey_stage", String))
_EXTERNAL_SOURCES = ("crm_engagement", "recotap", "salesnav", "signado", "events", "job_board", "news_feed")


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


async def _key_people(session: AsyncSession, company_ids: set[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """Up to five people to watch: those who've met or replied to us first, then senior people in the teams we sell to."""
    people = list((await session.execute(
        select(ProspectRecord.id, ProspectRecord.company_id, ProspectRecord.first_name, ProspectRecord.last_name, ProspectRecord.title, ProspectRecord.linkedin_url)
        .where(ProspectRecord.company_id.in_(company_ids), ProspectRecord.linkedin_url.is_not(None), ProspectRecord.linkedin_url != "")
    )).all())  # fmt: skip
    engaged = set((await session.scalars(
        select(_activities.c.contact_id).where(
            _activities.c.contact_id.in_([person.id for person in people]),
            or_(_activities.c.source == "email_reply", _activities.c.metadata["event_type"].astext == "reply_received", _activities.c.type == "meeting"),
        )
    )).all()) if people else set()  # fmt: skip
    grouped: dict[uuid.UUID, list[Any]] = {}
    for person in people:
        grouped.setdefault(person.company_id, []).append(person)

    def rank(person: Any) -> tuple[int, int]:
        title = person.title or ""
        return (0 if person.id in engaged else 1, 0 if _SENIOR.search(title) and _RELEVANT.search(title) else 1)

    return {
        company_id: [
            {"name": " ".join(part for part in (person.first_name, person.last_name) if part), "title": person.title, "linkedin_url": person.linkedin_url}
            for person in sorted(found, key=rank)[:KEY_PEOPLE]
        ]
        for company_id, found in grouped.items()
    }  # fmt: skip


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
    signals = list((await session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.domain.in_(domains)).order_by(IntentSignalRecord.created_at.desc()))).all())
    latest_score = {}
    for score in (await session.scalars(select(IntentScoreRecord).where(IntentScoreRecord.domain.in_(domains)).order_by(IntentScoreRecord.created_at))).all():
        latest_score[score.domain] = score.score
    people = await _key_people(session, company_ids) if company_ids else {}
    contexts = await past_context.build(session, company_ids)

    items = []
    for row in rows:
        deal = deals.get(row.deal_id) if row.deal_id else None
        ae, sdr = owners.get(deal.assigned_to_id) if deal and deal.assigned_to_id else None, owners.get(deal.sdr_id) if deal and deal.sdr_id else None
        own = [signal for signal in signals if signal.domain == row.domain]
        checked_found = [signal for signal in own if signal.source == "intent_agent"]
        previous = (_uploaded_signals(accounts.get(row.company_id)) + [f"{'+' if signal.polarity == 'positive' else '-'} {signal.type or 'signal'}: {signal.detail}" for signal in checked_found if signal.detail])[:PREVIOUS_SIGNALS]
        external = [
            {"source": signal.source, "type": signal.type, "person": None, "title": None, "detail": signal.detail, "date": signal.date, "url": signal.source_url}
            for signal in own
            if signal.source in _EXTERNAL_SOURCES and (row.last_checked_at is None or signal.created_at > row.last_checked_at)
        ][:SIGNALS_PER_ITEM]
        seen = recotap.get(row.company_id)
        items.append({
            "domain": row.domain, "company": row.company_name, "watch_reason": row.trigger_reason or f"{row.segment}_schedule", "segment": row.segment,
            "deal_id": str(row.deal_id) if row.deal_id else None, "deal_stage": deal.stage if deal else row.stage,
            "motion_fit": deal.motion_fit if deal and deal.stage == MQL_STAGE else None,
            "owner": {"ae": ae.name if ae else None, "sdr": sdr.name if sdr else None, "ae_active": bool(ae and ae.is_active), "sdr_active": bool(sdr and sdr.is_active)},
            "last_checked_at": row.last_checked_at.isoformat() if row.last_checked_at else None,
            "previous_intent_score": latest_score.get(row.domain, row.last_score), "previous_signals": previous, "past_context": contexts.get(row.company_id),
            "recotap": {"stage": seen.stage, "score": seen.score} if seen else None, "contacts": people.get(row.company_id, []), "external_signals": external, "events": [],
        })  # fmt: skip
    settings = settings_of(await load_settings(session))
    # Nested objects go as a JSON string, because Studio templates read top-level values.
    return {"mode": request.get("mode", "scan"), "batch_size": settings["batch_size"], "data": json.dumps({"items": items}, default=str)}
