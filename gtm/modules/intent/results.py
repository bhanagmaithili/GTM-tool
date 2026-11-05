"""Taking in a check's results (spec 7.3, 7.4, 8.5, 15.3 and 15.6). Every event applies once, by its idempotency key."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord, SourcingBatch
from gtm.modules.accounts.repo import find_by_domains
from gtm.modules.deals.models import DealRecord
from gtm.modules.intent.models import IntentAlertRecord, IntentScoreRecord, IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.people import who_to_contact
from gtm.modules.intent.vocabulary import JUNK_TAG, is_watching
from gtm.modules.notifications import events as notification_events
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord
from gtm.modules.sourcing.names import root_domain
from gtm.platform.types import utc_now_naive


def _score(value: Any) -> int | None:
    try:
        return max(0, min(10, int(float(value))))
    except (TypeError, ValueError):
        return None


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


async def _records(session: AsyncSession, event: dict[str, Any]) -> tuple[str, DealRecord | None, SourcingAccountRecord | None, IntentWatchRecord | None]:
    """The domain and the record an event is about: the deal it names, else whatever the watchlist has for it."""
    domain = root_domain(event.get("domain"))
    watch = await session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == domain)) if domain else None
    deal_id = _uuid(event.get("deal_id")) or (watch.deal_id if watch else None)
    deal = await session.get(DealRecord, deal_id) if deal_id else None
    row = await session.get(SourcingAccountRecord, watch.sourcing_account_id) if watch and watch.sourcing_account_id and not deal else None
    return domain, deal, row, watch


def _store_signals(session: AsyncSession, domain: str, deal: DealRecord | None, row: SourcingAccountRecord | None, items: list[Any], polarity: str, execution_id: str | None, now: datetime) -> None:
    for item in items:
        fields = item if isinstance(item, dict) else {"detail": str(item)}
        session.add(IntentSignalRecord(
            domain=domain, deal_id=deal.id if deal else None, sourcing_account_id=row.id if row else None, source=str(fields.get("source") or "intent_agent")[:32], polarity=polarity,
            type=fields.get("type"), detail=fields.get("detail") or fields.get("title"), date=fields.get("date"), source_url=fields.get("source_url") or fields.get("url"),
            strength=fields.get("strength"), is_trigger=bool(fields.get("is_trigger")), execution_id=execution_id, created_at=now,
        ))  # fmt: skip


async def _updated(session: AsyncSession, run: StudioRunRecord, event: dict[str, Any], now: datetime) -> bool:
    domain, deal, row, watch = await _records(session, event)
    if not domain:
        return False
    checked_at = str(event.get("checked_at") or event.get("idempotency_key") or now.isoformat())
    score, trend = _score(event.get("intent_score")), event.get("trend")
    inserted = await session.execute(insert(IntentScoreRecord).values(id=uuid.uuid4(), domain=domain, score=score, trend=trend, checked_at=checked_at, created_at=now).on_conflict_do_nothing(index_elements=["domain", "checked_at"]))
    if not inserted.rowcount:
        return False  # This check was already taken in.
    _store_signals(session, domain, deal, row, _list(event.get("new_signals")), "positive", run.execution_id, now)
    _store_signals(session, domain, deal, row, _list(event.get("negative_signals")), "negative", run.execution_id, now)
    if deal is not None:
        deal.intent_score, deal.intent_trend = score, trend
    if row is not None:
        row.intent, row.intent_trend = score, trend
    if watch is not None:
        watch.last_checked_at, watch.last_score, watch.trigger_reason, watch.triggered_at, watch.failed_checks, watch.updated_at = now, score, None, None, 0, now
    return True


async def _high_trigger(session: AsyncSession, event: dict[str, Any], now: datetime) -> bool:
    domain, deal, row, watch = await _records(session, event)
    if not domain:
        return False
    # Studio is told too, but what someone asked for holds whatever comes back (spec section 11).
    if deal is not None and not is_watching(deal.keep_watching, deal.watch_until, now.date()):
        return False
    key = str(event.get("idempotency_key") or f"{domain}:{event.get('checked_at') or now.isoformat()}")
    alert = event.get("alert") if isinstance(event.get("alert"), dict) else {}
    new_account = alert.get("new_account") if isinstance(alert.get("new_account"), dict) else None
    kind = alert.get("kind")
    if kind == "champion_moved" and new_account:
        row = await _champion_moved(session, alert, new_account, now) or row
    # The agent doesn't always name anyone, and the chat post, the email and the alert all say who to contact.
    company_id = deal.company_id if deal is not None else row.company_id if row is not None else None
    if company_id and not alert.get("contacts"):
        alert = {**alert, "contacts": await who_to_contact(session, company_id, deal.id if deal is not None else None)}
    triggers = _list(event.get("triggers"))
    title = str(alert.get("title") or (triggers[0].get("title") if triggers and isinstance(triggers[0], dict) else (triggers[0] if triggers else "")) or "High intent")
    alert_id = uuid.uuid4()
    silent = (await notification_settings.load(session)).intent_silent_mode
    inserted = await session.execute(
        insert(IntentAlertRecord).values(
            id=alert_id, silent=silent, idempotency_key=key, domain=domain, deal_id=deal.id if deal else None, sourcing_account_id=row.id if row else None, kind=kind, title=title, notify=event.get("notify"),
            intent_score=_score(event.get("intent_score")), trend=event.get("trend"), triggers=triggers, payload=alert, status="open", created_at=now,
        ).on_conflict_do_nothing(index_elements=["idempotency_key"])
    )  # fmt: skip
    if not inserted.rowcount:
        return False
    if deal is not None:
        deal.high_intent, deal.high_intent_payload = True, alert
    if row is not None:
        row.high_intent, row.high_intent_payload = True, alert
    # Silent mode keeps it, shows it, and tells nobody. It isn't sent later (spec 31.3).
    if not silent:
        await notification_events.high_intent(session, alert_id, domain, deal, row, watch, event, alert, now)
    return True


async def _company_for(session: AsyncSession, name: str, domain: str, now: datetime) -> uuid.UUID:
    found = await find_by_domains(session, [domain])
    if domain in found:
        return found[domain]
    batch = SourcingBatch(filename="Intent tracking", status="completed", total_rows=1, processed_rows=1, created_companies=1, meta={"source": "intent_tracking"}, created_by_name="Intent tracking", created_at=now, updated_at=now)
    session.add(batch)
    await session.flush()
    account = AccountRecord(id=uuid.uuid4(), name=name, domain=domain, sourcing_batch_id=batch.id, created_by_name="Intent tracking", events=[], use_case=[], created_at=now, updated_at=now)
    session.add(account)
    await session.flush()
    return account.id


async def _champion_moved(session: AsyncSession, alert: dict[str, Any], new_account: dict[str, Any], now: datetime) -> SourcingAccountRecord | None:
    """Someone we know moved company (spec 15.6): the new company and the person go in the CRM, and the account goes on the action items card."""
    domain = root_domain(new_account.get("domain"))
    name = str(new_account.get("company") or domain)
    if not domain:
        return None
    company_id = await _company_for(session, name, domain, now)
    person = str(new_account.get("person") or "").strip()
    if person:
        first, _, last = person.partition(" ")
        same = await session.scalar(select(ProspectRecord.id).where(ProspectRecord.company_id == company_id, ProspectRecord.first_name == first, ProspectRecord.last_name == (last or None)))
        if same is None:
            session.add(ProspectRecord(id=uuid.uuid4(), company_id=company_id, first_name=first, last_name=last or None, title=new_account.get("title"), created_at=now, updated_at=now))
    row = await session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.section == "sales", SourcingAccountRecord.domain == domain, SourcingAccountRecord.is_test.is_(False)))
    if row is None:
        row = SourcingAccountRecord(
            section="sales", motion="M1", domain=domain, company_name=name, company_id=company_id, status="backlog", research={"reason": alert.get("why_now")}, research_history=[],
            routing_notes=[{"motion": "M1", "reason": "A champion moved here", "person": person, "at": now.isoformat()}], review_loop_state="none", backlog_at=now, created_at=now, updated_at=now,
        )  # fmt: skip
        session.add(row)
        await session.flush()
    return row


async def _mql_qualified(session: AsyncSession, event: dict[str, Any], now: datetime) -> bool:
    deal = await session.get(DealRecord, _uuid(event.get("deal_id"))) if _uuid(event.get("deal_id")) else None
    if deal is None or deal.mql_qualified_at is not None:
        return False  # Each MQL is qualified once.
    motion_fit, reason = event.get("motion_fit"), event.get("reason")
    deal.mql_qualified_at, deal.mql_reason, deal.motion_fit = now, reason, motion_fit if motion_fit in ("M1", "M2", "M3", "M4") else None
    if event.get("junk"):
        if JUNK_TAG not in (deal.tags or []):
            deal.tags = [*(deal.tags or []), JUNK_TAG]
        return True
    if motion_fit == "M3" or event.get("route") == "partnerships":
        company = await session.get(AccountRecord, deal.company_id) if deal.company_id else None
        domain = root_domain(company.domain) if company else ""
        if company and domain:
            existing = await session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.section == "partner", SourcingAccountRecord.domain == domain, SourcingAccountRecord.is_test.is_(False)))
            if existing is None:
                session.add(SourcingAccountRecord(
                    section="partner", motion="M3", domain=domain, company_name=company.name, company_id=company.id, status="pending_review", research={"reason": reason, "verdict": event.get("verdict"), "tier": event.get("tier")},
                    research_history=[], routing_notes=[{"motion": "M3", "reason": reason, "routed_from": "MQL gate", "deal_id": str(deal.id), "at": now.isoformat()}], tier=event.get("tier") if event.get("tier") in ("A", "B", "C") else None,
                    verdict=event.get("verdict") if event.get("verdict") in ("Target", "Needs review", "Non-target") else None, review_loop_state="none", created_at=now, updated_at=now,
                ))  # fmt: skip
    return True


async def apply(session: AsyncSession, run: StudioRunRecord, output: dict[str, Any], now: datetime) -> dict[str, int]:
    """Apply a run's events. The caller commits. An account with status "error" sends none, so it stays due for the next scan."""
    tally = {"updated": 0, "high_intent_alerts": 0, "mql_qualified": 0}
    for event in _list(output.get("events")):
        if not isinstance(event, dict):
            continue
        name = event.get("event")
        if name == "intent.updated":
            tally["updated"] += 1 if await _updated(session, run, event, now) else 0
        elif name == "intent.high_trigger":
            tally["high_intent_alerts"] += 1 if await _high_trigger(session, event, now) else 0
        elif name == "mql.qualified":
            tally["mql_qualified"] += 1 if await _mql_qualified(session, event, now) else 0
    return tally


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime | None = None, partial: bool = False) -> None:
    """End an intent run, taking in its results once."""
    at = now or utc_now_naive()
    if output and run.ingested_at is None:
        tally = await apply(session, run, output, at)
        run.ingested_at = at
        reported = output.get("counts") if isinstance(output.get("counts"), dict) else {}
        run.counts = {**(run.counts or {}), **reported, **tally, "partial": partial, "duration_sec": int((at - run.started_at).total_seconds()) if run.started_at else None}
        run.results = output.get("results") if isinstance(output.get("results"), list) else None
        run.health = output.get("health") if isinstance(output.get("health"), dict) else run.health
    run.status, run.ended_at, run.error = status, at, error
